"""
kenforma.ui.product_set_material
================================
Ctrl+K Set Material… — source adapter. No Qt.

The only write is the ``material=`` keyword of the ``Part(...)`` the
runner shows (``part`` first, else the first). A ``Material.<preset>(...)``
value is replaced; a missing keyword is added as the last keyword;
a positional material is that material. Never append
``part.material = ...`` (the setter drops the viewport hue). Preview
never mutates the live Part; preflight is ``copy.deepcopy`` then
``FeatureEvaluator.evaluate(use_cache=False)``. After the write, a
verify re-run of the edited source must list the chosen preset.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import os

from kenforma.ui._source_rewrite import char_offset
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse
from kenforma.ui.source_undo import apply_replace_spans


KEY_SET_MATERIAL = 'set_material'
TITLE = 'Set Material…'
KEYWORDS = (
    'set material',
    'change material',
    'material',
    'aluminum',
    'steel',
    'titanium',
    'inconel',
    'carbon fiber',
)
GROUP = 'Features'
CTX = 'part'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
OK_TOOLTIP = 'Write the material into Part(...) and rebuild.'
OBJECT_NAME = 'setMaterialDialog'

PRESETS = ('aluminum', 'steel', 'titanium', 'inconel', 'carbon_fiber')
PRESET_METHODS = frozenset(PRESETS + ('default',))

PART_ONLY = 'Set Material works on a part. Open a part file first.'
SAME_MATERIAL = (
    'The part already uses {name}. Pick another material, or close this dialog.'
)
CUSTOM_MATERIAL = (
    'This part sets material= to {expr}, not a Material preset. '
    'Edit that line in the editor, or change it to Material.default(), '
    'then reopen Set Material….'
)
NEED_IMPORT = (
    "The script does not import Material. Add Material to the "
    "'from kenforma.part import' line, then reopen Set Material…."
)
VERIFY_FAILED = (
    'The part still uses {old} after the edit at line {lineno}. '
    'The edit was rolled back. Edit the material= line by hand, '
    'then reopen Set Material….'
)
UNCHANGED = (
    'The material was not changed: {error} (line {lineno}). '
    'Fix that line, then reopen Set Material….'
)
INTERNAL_ERROR = (
    'The material was not changed (Set Material… hit an internal error: '
    '{error}). Your script was left as it was. Close this dialog, then '
    'reopen Set Material…; report this if it repeats.'
)
REWRITE_FAILED = 'could not rewrite Part(...)'


def window_is_assembly(window) -> bool:
    result = getattr(window, '_mate_result', None)
    return getattr(result, 'assembly', None) is not None


def window_is_drawing(window) -> bool:
    path = getattr(window, '_file_path', None)
    if path is None:
        return False
    suffix = getattr(path, 'suffix', None)
    if suffix is None:
        text = str(path)
        suffix = text[text.rfind('.'):] if '.' in text else ''
    return str(suffix).lower() == '.kendraw'


def window_is_part(window) -> bool:
    if window is None:
        return False
    ctx = getattr(window, '_ui_context', None)
    if callable(ctx):
        try:
            return ctx() == 'part'
        except Exception:
            pass
    if window_is_assembly(window) or window_is_drawing(window):
        return False
    return True


def current_source(window) -> str:
    editor = getattr(window, '_editor', None)
    getter = getattr(editor, 'text', None)
    if callable(getter):
        return str(getter() or '')
    return ''


def set_material_disabled_reason(window) -> str:
    if not window_is_part(window):
        return PART_ONLY
    return ''


def set_material_command_enabled(window) -> bool:
    return not set_material_disabled_reason(window)


def _preset_material(preset: str):
    from kenforma.part import Material

    factory = getattr(Material, preset, None)
    if not callable(factory):
        return None
    return factory()


def preset_rows(_selection_so_far=()) -> tuple[tuple[str, str], ...]:
    """Combo rows from ``Material.<preset>().name`` at runtime."""
    rows = []
    for preset in PRESETS:
        material = _preset_material(preset)
        if material is None:
            continue
        rows.append((str(material.name), preset))
    return tuple(rows)


def unwrap_preset(selection) -> str | None:
    if isinstance(selection, str):
        return selection if selection in PRESETS else None
    if isinstance(selection, (tuple, list)):
        if not selection:
            return None
        return unwrap_preset(selection[0])
    return None


def undo_label(preset: str) -> str:
    material = _preset_material(preset)
    name = str(getattr(material, 'name', '') or preset)
    return f'Set material: {name}'


def status_message(preset: str, lineno: int) -> str:
    return f'Set material = Material.{preset}() at line {lineno}.'


def verify_failed_message(old: str, lineno: int) -> str:
    return VERIFY_FAILED.format(old=old, lineno=lineno)


def unchanged_message(error: str, lineno: int) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text, lineno=lineno)


def internal_error_message(error: str) -> str:
    text = (error or '').strip() or 'unknown error'
    return INTERNAL_ERROR.format(error=text)


def _part_assign(tree):
    """The ``X = Part(...)`` the runner shows: ``part`` first, else the first.

    Mirrors ``KenformaRunner._extract_part`` so the write, the SAME check
    and the verify all look at one Part.
    """
    found = []
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        if (isinstance(func, ast.Name) and func.id == 'Part') or (
                isinstance(func, ast.Attribute) and func.attr == 'Part'):
            found.append(node)
    for node in found:
        if node.targets[0].id == 'part':
            return node
    return found[0] if found else None


def _part_call(tree):
    assign = _part_assign(tree)
    return None if assign is None else assign.value


def _material_keyword(call):
    for keyword in call.keywords:
        if keyword.arg == 'material':
            return keyword
    if len(call.args) >= 2 and not any(
            isinstance(arg, ast.Starred) for arg in call.args[:2]):
        # Part(units, material, ...): the second positional is material=.
        return ast.keyword(arg='material', value=call.args[1])
    return None


def _is_preset_call(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if not isinstance(func.value, ast.Name) or func.value.id != 'Material':
        return False
    return func.attr in PRESET_METHODS


def _node_text(source: str, node) -> str:
    text = ast.get_source_segment(source, node)
    if text:
        return text
    try:
        return ast.unparse(node)
    except Exception:
        return ''


def material_is_imported(tree) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        module = node.module or ''
        if module not in ('kenforma.part', 'kenforma'):
            continue
        for alias in node.names:
            if alias.name == '*':
                return True
            if alias.name == 'Material' and alias.asname in (None, 'Material'):
                return True
    return False


def write_block_reason(source: str) -> str:
    """CUSTOM_MATERIAL / NEED_IMPORT when the source cannot take the write."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return ''
    call = _part_call(tree)
    if call is not None:
        keyword = _material_keyword(call)
        if keyword is not None and not _is_preset_call(keyword.value):
            expr = _node_text(source, keyword.value) or '…'
            return CUSTOM_MATERIAL.format(expr=expr)
    if not material_is_imported(tree):
        return NEED_IMPORT
    return ''


def material_note(window, selection) -> str:
    preset = unwrap_preset(selection)
    part = getattr(window, '_last_part', None)
    current = getattr(getattr(part, 'material', None), 'name', None)
    if preset:
        chosen = _preset_material(preset)
        if (
            current
            and chosen is not None
            and str(chosen.name) == str(current)
        ):
            return SAME_MATERIAL.format(name=current)
    return write_block_reason(current_source(window))


def _last_arg_node(call):
    nodes = list(call.args)
    for keyword in call.keywords:
        nodes.append(keyword)
    if not nodes:
        return None
    return max(
        nodes,
        key=lambda node: (
            getattr(node, 'end_lineno', None) or node.lineno,
            getattr(node, 'end_col_offset', None) or 0,
        ),
    )


def _line_indent(source: str, lineno: int) -> str:
    lines = source.splitlines()
    if not (1 <= lineno <= len(lines)):
        return '    '
    line = lines[lineno - 1]
    return line[:len(line) - len(line.lstrip())]


def _replace_material_value(source: str, keyword, preset: str) -> str | None:
    value = keyword.value
    start = char_offset(source, value.lineno, value.col_offset)
    end_line = value.end_lineno or value.lineno
    end_col = value.end_col_offset
    if end_col is None or start is None:
        return None
    end = char_offset(source, end_line, end_col)
    if end is None:
        return None
    return source[:start] + f'Material.{preset}()' + source[end:]


def _add_material_keyword(source: str, call, preset: str) -> str | None:
    piece = f'Material.{preset}()'
    end_line = call.end_lineno or call.lineno
    end_col = call.end_col_offset
    if end_col is None:
        return None
    end = char_offset(source, end_line, end_col)
    if end is None or end < 1 or source[end - 1] != ')':
        return None
    paren = end - 1
    last = _last_arg_node(call)
    if last is None:
        return source[:paren] + f'material={piece}' + source[paren:]
    last_end_col = last.end_col_offset
    if last_end_col is None:
        return None
    last_end = char_offset(
        source, last.end_lineno or last.lineno, last_end_col)
    if last_end is None:
        return None
    between = source[last_end:paren]
    code = ''.join(
        row.split('#', 1)[0] for row in between.splitlines(keepends=True))
    has_comma = ',' in code
    kw = f'material={piece}'
    line_start = source.rfind('\n', 0, paren) + 1
    paren_alone = not source[line_start:paren].strip()
    if '\n' in between and paren_alone:
        indent = _line_indent(source, last.lineno)
        head = source[:last_end] + ('' if has_comma else ',')
        return (head + source[last_end:line_start]
                + f'{indent}{kw},\n' + source[line_start:])
    if '\n' in between or (last.end_lineno or last.lineno) != end_line:
        indent = _line_indent(source, last.lineno)
        sep = '' if has_comma else ','
        return source[:last_end] + f'{sep}\n{indent}{kw}' + source[last_end:]
    if has_comma:
        return source[:paren] + f' {kw}' + source[paren:]
    return source[:paren] + f', {kw}' + source[paren:]


def _material_lineno(text: str) -> int:
    tree = _parse(text)
    if isinstance(tree, Refusal):
        return 0
    call = _part_call(tree)
    if call is None:
        return 0
    keyword = _material_keyword(call)
    if keyword is None:
        return call.end_lineno or call.lineno
    value = keyword.value
    return value.lineno or keyword.lineno


def plan_set_material(source: str, preset: str) -> 'SourceEdit | Refusal':
    """Rewrite ``Part(..., material=Material.<preset>())``."""
    if preset not in PRESETS:
        return _refuse(unchanged_message('pick a shipped material', 0))
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    call = _part_call(tree)
    if call is None:
        return _refuse(unchanged_message('no Part(...) call', 0))
    keyword = _material_keyword(call)
    if keyword is None:
        text = _add_material_keyword(source, call, preset)
    elif _is_preset_call(keyword.value):
        text = _replace_material_value(source, keyword, preset)
    else:
        expr = _node_text(source, keyword.value) or '…'
        return _refuse(CUSTOM_MATERIAL.format(expr=expr))
    if not text:
        return _refuse(unchanged_message(REWRITE_FAILED, 0))
    try:
        compile(text, '<set-material>', 'exec')
    except SyntaxError:
        return _refuse(unchanged_message(REWRITE_FAILED, 0))
    lineno = _material_lineno(text)
    return SourceEdit(
        text=text,
        call_line=lineno,
        summary=status_message(preset, lineno),
        base=source,
    )


def preflight_set_material(part, preset: str) -> str:
    """Empty when deepcopy + uncached OCC confirm do not raise a build error."""
    if part is None or preset not in PRESETS:
        return 'the part has no material to replace'
    material = _preset_material(preset)
    if material is None:
        return 'the part has no material to replace'
    try:
        clone = copy.deepcopy(part)
        clone.material = material
    except Exception as exc:
        return str(exc).strip() or 'the part has no material to replace'
    try:
        with _checkpoints_off():
            _confirm_uncached(clone)
    except _feature_build_error() as exc:
        return str(exc).strip() or 'rebuild failed'
    return ''


def apply_set_material_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_part(window):
        refused = _refuse(PART_ONLY)
        _show_window_error(window, refused)
        return refused
    preset = unwrap_preset(selection)
    if preset is None:
        refused = _refuse(unchanged_message('pick a shipped material', 0))
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    blocked = write_block_reason(source)
    if blocked:
        refused = _refuse(blocked)
        _show_window_error(window, refused)
        return refused
    part = getattr(window, '_last_part', None)
    current = getattr(getattr(part, 'material', None), 'name', None)
    chosen = _preset_material(preset)
    if current and chosen is not None and str(chosen.name) == str(current):
        refused = _refuse(SAME_MATERIAL.format(name=current))
        _show_window_error(window, refused)
        return refused
    edit = plan_set_material(source, preset)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    try:
        pre = preflight_set_material(part, preset)
    except Exception as exc:
        refused = _refuse(internal_error_message(
            f'{type(exc).__name__}: {exc}'))
        _show_window_error(window, refused)
        return refused
    if pre:
        refused = _refuse(unchanged_message(pre, edit.call_line))
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    wrote = _write_edit(window, source, edit, label=undo_label(preset))
    if not wrote:
        refused = _refuse(unchanged_message(
            'the editor rejected the write', edit.call_line))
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
            window, source, edit, prior_dirty,
            unchanged_message(outcome.message, edit.call_line),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(edit.text)
    except _feature_build_error() as exc:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(str(exc), edit.call_line))
    except Exception as exc:
        # Not an expected build failure: never leave the write behind
        # (and never let it escape the OK slot, which aborts the app).
        return _roll_back(
            window, source, edit, prior_dirty,
            internal_error_message(f'{type(exc).__name__}: {exc}'))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(error, edit.call_line))
    leftover = getattr(verified, 'part', None)
    if leftover is None:
        leftover = getattr(window, '_last_part', None)
    want = str(getattr(chosen, 'name', '') or '')
    got = getattr(getattr(leftover, 'material', None), 'name', None)
    if got != want:
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(current or str(got or ''), edit.call_line))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_set_material(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ComboClearDialog, ComboField, dialog_parent, open_clear_dialog,
        )

        def _rows(_so_far):
            return preset_rows()

        def _note(selection):
            return material_note(window, selection)

        reason = set_material_disabled_reason(window)
        dialog = ComboClearDialog(
            dialog_parent(window),
            window=window,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(ComboField('Material', 'Material', _rows),),
            note_fn=_note,
            apply_fn=apply_set_material_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        _preselect_current(dialog, window)
        if window is not None:
            window._set_material_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def _preselect_current(dialog, window) -> None:
    combos = getattr(dialog, '_combos', None) or ()
    if not combos:
        return
    combo = combos[0]
    part = getattr(window, '_last_part', None)
    name = getattr(getattr(part, 'material', None), 'name', None)
    if not name:
        return
    for index in range(combo.count()):
        if combo.itemText(index) == name:
            combo.setCurrentIndex(index)
            return


def _write_edit(window, source: str, edit: SourceEdit, *, label: str) -> bool:
    replace_fn = getattr(window, '_replace_feature_source', None)
    if callable(replace_fn):
        return bool(replace_fn(edit.text, label=label))
    editor = getattr(window, '_editor', None)
    writer = getattr(editor, 'replace_spans', None)
    if callable(writer):
        span = replacement_span(source, edit.text)
        if span is None:
            return True
        stack = getattr(window, '_feature_source_undo', lambda: None)()
        apply_replace_spans(
            writer, [span], label=label, source_undo=stack)
        return True
    if editor is not None and hasattr(editor, 'setText'):
        editor.setText(edit.text)
        return True
    return False


@contextlib.contextmanager
def _checkpoints_off():
    """Checkpoints off for the block; the env is restored after it."""
    present = CHECKPOINT_ENV in os.environ
    previous = os.environ.get(CHECKPOINT_ENV)
    os.environ[CHECKPOINT_ENV] = '0'
    try:
        yield
    finally:
        if present:
            os.environ[CHECKPOINT_ENV] = previous
        else:
            os.environ.pop(CHECKPOINT_ENV, None)


def _verify_edited_source(text: str):
    """Re-run the edited source with checkpoints off. Restore the env."""
    from kenforma.runner import KenformaRunner

    with _checkpoints_off():
        result = KenformaRunner().run_source(text)
        _confirm_uncached(getattr(result, 'part', None))
        return result


def _step_export():
    try:
        return __import__('kenforma.export.step', fromlist=['FeatureEvaluator'])
    except ImportError:
        return None


def _feature_build_error():
    step = _step_export()
    exc = getattr(step, 'FeatureBuildError', None) if step is not None else None
    return exc if isinstance(exc, type) else ()


def _confirm_uncached(part) -> None:
    """OCC confirm with ``use_cache=False``. Missing OCC is not a refusal."""
    if part is None:
        return
    step = _step_export()
    if step is None:
        return
    evaluator = getattr(step, 'FeatureEvaluator', None)
    if evaluator is None:
        return
    unavailable = getattr(step, 'ExportUnavailableError', None)
    try:
        evaluator(part).evaluate(use_cache=False)
    except Exception as exc:
        if unavailable is not None and isinstance(exc, unavailable):
            return
        raise


def _first_error(result) -> str:
    for item in list(getattr(result, 'errors', None) or ()):
        text = str(item).strip() if item is not None else ''
        if text:
            return text
    return ''


def _roll_back(window, source, edit, prior_dirty, message, *,
               kept_message=None):
    restored = try_roll_back_edit(
        window, source, edit.text,
        prior_dirty=prior_dirty, rebuild=True)
    if not restored:
        refused = Refusal(ROLLBACK_EDIT_KEPT, kept_message or message)
        show_kept_edit(window, refused)
        return refused
    refused = _refuse(message)
    _show_window_error(window, refused)
    return refused


def _refuse(message: str) -> Refusal:
    return Refusal((message or '').strip() or UNCHANGED.format(
        error='rebuild failed', lineno=0))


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
    'CHECKPOINT_ENV',
    'CTX',
    'CUSTOM_MATERIAL',
    'GROUP',
    'INTERNAL_ERROR',
    'KEY_SET_MATERIAL',
    'KEYWORDS',
    'NEED_IMPORT',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'PART_ONLY',
    'PRESETS',
    'REWRITE_FAILED',
    'SAME_MATERIAL',
    'TITLE',
    'UNCHANGED',
    'VERIFY_FAILED',
    'apply_set_material_to_window',
    'bind_set_material',
    'current_source',
    'internal_error_message',
    'material_note',
    'plan_set_material',
    'preflight_set_material',
    'preset_rows',
    'set_material_command_enabled',
    'set_material_disabled_reason',
    'status_message',
    'undo_label',
    'unwrap_preset',
    'write_block_reason',
)
