"""
kenforma.ui.product_symmetric_mate
==================================
Ctrl+K Symmetric Mate… — source adapter. No Qt.

Always appends ``asm.mate_symmetric(...)`` after the last top-level
statement (end of the script). Preview never mutates the live
assembly; preflight is ``copy.deepcopy``. After the write, a verify
re-run of the edited source must settle the named symmetric mate.
"""

from __future__ import annotations

import copy
import os

from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.mate_emit import (
    _assembly_name,
    existing_mate_names,
    instance_variables,
)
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


KEY = 'symmetric_mate'
KEY_SYMMETRIC_MATE = KEY
TITLE = 'Symmetric Mate…'
KEYWORDS = (
    'symmetric mate', 'symmetric', 'symmetry', 'mate symmetric',
    'mirror', 'mirrored', 'plane',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Add the symmetric mate and re-solve.'
OBJECT_NAME = 'symmetricMateDialog'
HOST_FALLBACK = 'asm'
CANONICAL_FACES = ('+X', '-X', '+Y', '-Y', '+Z', '-Z')
RESIDUAL_LIMIT = 1e-6
_ZWSP = '\u200b'

ASSEMBLY_ONLY = (
    'Symmetric Mate works on an assembly. Open an assembly document first.'
)
NEED_THREE_PARTS = (
    'Symmetric Mate needs three components that each have their own '
    'variable in the script: two to mirror and one that holds the '
    'plane. Insert another part with name= and its own variable, then '
    'open Symmetric Mate again.'
)
SAME_PART = (
    'The first and second faces must be on different components. '
    'Choose another Second component.'
)
PLANE_PART = (
    'The plane must be on a third component, not on the first or '
    'second. Choose another Plane component.'
)
NOT_SETTLED = (
    'The symmetric mate on {a} ({fa}) and {b} ({fb}) about {p} ({fp}) '
    'did not settle. The edit was rolled back. Choose faces that can '
    'mirror across the plane.'
)
UNCHANGED = (
    'The mate was not added: {error}. The edit was rolled back.'
)
NOT_WRITTEN = (
    'The mate was not added: {error}. Nothing was written.'
)
ADDED_LINE = 'Added {call} at line {lineno}.'
KERNEL_PREFIX = 'Assembly.mate_symmetric:'
_KERNEL_WORDS = (
    ('face_a', 'the first face'),
    ('face_b', 'the second face'),
    ('instances', 'components'),
    ('instance', 'component'),
)


def current_assembly(window):
    """Live assembly on ``window._mate_result``, or ``None``."""
    return getattr(getattr(window, '_mate_result', None), 'assembly', None)


def _source_tree(source: str):
    return _parse(source or '')


def instance_variable_map(source: str) -> dict[str, str]:
    tree = _source_tree(source)
    if isinstance(tree, Refusal):
        return {}
    return instance_variables(tree)


def instance_rows(window) -> tuple[tuple[str, str], ...]:
    """``(label, instance_name)`` in insert order, only named variables."""
    source = current_source(window)
    variables = instance_variable_map(source)
    if not variables:
        return ()
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    assembly = current_assembly(window)
    for inst in getattr(assembly, 'instances', ()) or ():
        name = str(getattr(inst, 'name', '') or '').strip()
        if name and name in variables and name not in seen:
            rows.append((name, name))
            seen.add(name)
    for name in variables:
        if name not in seen:
            rows.append((name, name))
            seen.add(name)
    return tuple(rows)


def face_rows(_so_far=()) -> tuple[tuple[str, str], ...]:
    return tuple((face, face) for face in CANONICAL_FACES)


def seed_symmetric_mate_from_selection(selection):
    """Map a viewport / assembly face preselection to dialog fields.

    Faces are read oldest-first (pick order) and grouped by instance;
    the first face picked on each instance is used. The first
    instance becomes First, the second becomes Second and the third
    becomes Plane. Returns ``None`` when the selection is empty or
    unreadable. Missing roles are ``''`` so the form keeps its
    defaults for them.
    """
    if selection is None or isinstance(selection, (str, bytes)):
        return None
    try:
        items = list(selection)
    except TypeError:
        return None
    order: list[str] = []
    first_face: dict[str, str] = {}
    for item in items:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        inst = str(item[0] or '').strip()
        face = str(item[1] or '').strip()
        if not inst or not face or inst in first_face:
            continue
        first_face[inst] = face
        order.append(inst)
    if not order:
        return None
    out: list[str] = []
    for slot in range(3):
        if slot < len(order):
            out.extend((order[slot], first_face[order[slot]]))
        else:
            out.extend(('', ''))
    return tuple(out)


def symmetric_mate_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if len(instance_variable_map(current_source(window))) < 3:
        return NEED_THREE_PARTS
    return ''


def symmetric_mate_command_enabled(window) -> bool:
    return not symmetric_mate_disabled_reason(window)


def next_symmetric_name(source: str) -> str:
    existing = set(existing_mate_names(source or ''))
    if 'symmetric' not in existing:
        return 'symmetric'
    n = 2
    while f'symmetric_{n}' in existing:
        n += 1
    return f'symmetric_{n}'


def format_symmetric_mate_call(
    inst_a: str, face_a: str, inst_b: str, face_b: str,
    inst_p: str, face_p: str, name: str, *, host: str = HOST_FALLBACK,
) -> str:
    """One ``host.mate_symmetric`` call with three ``.face(...)`` refs."""
    return (
        f'{host}.mate_symmetric({inst_a}.face({face_a!r}), '
        f'{inst_b}.face({face_b!r}), {inst_p}.face({face_p!r}), '
        f'name={name!r})'
    )


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def not_settled_message(
    inst_a: str, face_a: str, inst_b: str, face_b: str,
    inst_p: str, face_p: str,
) -> str:
    return NOT_SETTLED.format(
        a=inst_a or 'the first component', fa=face_a or 'its face',
        b=inst_b or 'the second component', fb=face_b or 'its face',
        p=inst_p or 'the plane component', fp=face_p or 'its face')


def user_facing_error(error: str) -> str:
    """Kernel prefix off, trailing period off, so the wrapper has one stop."""
    text = (error or '').strip() or 'rebuild failed'
    if text.startswith(KERNEL_PREFIX):
        text = text[len(KERNEL_PREFIX):].lstrip()
    for kernel, plain in _KERNEL_WORDS:
        text = text.replace(kernel, plain)
    return text.rstrip('.')


def unchanged_message(error: str) -> str:
    return UNCHANGED.format(error=user_facing_error(error))


def not_written_message(error: str) -> str:
    return NOT_WRITTEN.format(error=user_facing_error(error))


def strip_zwsp(text: str) -> str:
    return (text or '').replace(_ZWSP, '')


def wrap_note_breaks(text: str) -> str:
    """ZWSP so a long instance name or face list can wrap."""
    clean = strip_zwsp(text or '')
    if 'mate_symmetric(' in clean:
        return clean.replace('mate_symmetric(', 'mate_symmetric(' + _ZWSP)
    return clean


def format_exception(exc: BaseException) -> str:
    text = str(exc).strip()
    return text or exc.__class__.__name__


def validate_symmetric_mate(
    *,
    inst_a: str,
    inst_b: str,
    inst_p: str,
    face_a: str | None = None,
    face_b: str | None = None,
    face_p: str | None = None,
    assembly=None,
) -> str:
    """Live-dialog / Qt-free refusal, or ``''`` when OK may write."""
    a = (inst_a or '').strip()
    b = (inst_b or '').strip()
    p = (inst_p or '').strip()
    if a and a == b:
        return SAME_PART
    if p and p in (a, b):
        return PLANE_PART
    return ''


def preflight_symmetric_mate(
    assembly, inst_a: str, face_a: str, inst_b: str, face_b: str,
    inst_p: str, face_p: str, name: str,
) -> str:
    """Empty when deepcopy + ``mate_symmetric`` + ``solve_assembly`` runs.

    Pure Python on a copy. Must not import ``kenforma.export``.
    """
    if assembly is None:
        return 'the assembly is missing'
    try:
        clone = copy.deepcopy(assembly)
        a = clone.get_instance(inst_a)
        b = clone.get_instance(inst_b)
        p = clone.get_instance(inst_p)
        clone.mate_symmetric(
            a.face(face_a), b.face(face_b), p.face(face_p), name=name)
        from kenforma.assembly.solver import solve_assembly
        solve_assembly(clone)
    except Exception as exc:
        return format_exception(exc)
    return ''


def plan_symmetric_mate(
    source: str, inst_a: str, face_a: str, inst_b: str, face_b: str,
    inst_p: str, face_p: str,
) -> 'SourceEdit | Refusal':
    """Append ``host.mate_symmetric`` after the last top-level statement."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    variables = instance_variables(tree)
    var_a = variables.get(inst_a)
    var_b = variables.get(inst_b)
    var_p = variables.get(inst_p)
    if not var_a or not var_b or not var_p:
        return _refuse(NEED_THREE_PARTS)
    host = _assembly_name(tree) or HOST_FALLBACK
    name = next_symmetric_name(source)
    call = format_symmetric_mate_call(
        var_a, face_a, var_b, face_b, var_p, face_p, name, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def _fail(window, message: str) -> Refusal:
    refused = _refuse(message)
    _show_window_error(window, refused)
    return refused


def apply_symmetric_mate_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        return _fail(window, ASSEMBLY_ONLY)
    inst_a, face_a, inst_b, face_b, inst_p, face_p = _unwrap_selection(
        selection)
    source = current_source(window)
    note = validate_symmetric_mate(
        inst_a=inst_a, inst_b=inst_b, inst_p=inst_p,
        face_a=face_a, face_b=face_b, face_p=face_p)
    if note:
        return _fail(window, note)
    if len(instance_variable_map(source)) < 3:
        return _fail(window, NEED_THREE_PARTS)
    edit = plan_symmetric_mate(
        source, inst_a, face_a, inst_b, face_b, inst_p, face_p)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    name = next_symmetric_name(source)
    assembly = current_assembly(window)
    try:
        pre = preflight_symmetric_mate(
            assembly, inst_a, face_a, inst_b, face_b, inst_p, face_p, name)
    except Exception as exc:
        return _fail(window, not_written_message(format_exception(exc)))
    if pre:
        return _fail(window, not_written_message(pre))
    prior_dirty = bool(getattr(window, '_dirty', False))
    wrote = _write_edit(window, source, edit)
    if not wrote:
        return _fail(window, not_written_message('the editor rejected the write'))
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(outcome.message),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=False)
    except Exception as exc:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(format_exception(exc)))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(
            window, source, edit, prior_dirty, unchanged_message(error))
    if symmetric_did_not_settle(verified, name):
        return _roll_back(
            window, source, edit, prior_dirty,
            not_settled_message(
                inst_a, face_a, inst_b, face_b, inst_p, face_p))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_symmetric_mate(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            dialog_parent, open_clear_dialog,
        )
        from kenforma.ui.product_symmetric_mate_dialog import (
            SymmetricMateDialog,
        )

        reason = symmetric_mate_disabled_reason(window)
        dialog = SymmetricMateDialog(
            dialog_parent(window), window=window)
        if window is not None:
            window._symmetric_mate_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def symmetric_residual(result, name: str):
    """Named symmetric residual on a verify ``RunResult``, or ``None``."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        assembly = getattr(result, 'assembly', None)
        solve = getattr(assembly, '_last_solve', None)
    residuals = getattr(solve, 'residuals', None) or {}
    if name not in residuals:
        return None
    try:
        return float(residuals[name])
    except (TypeError, ValueError):
        return None


def symmetric_did_not_settle(result, name: str) -> bool:
    """True when verify must refuse: not converged, or residual too large."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        assembly = getattr(result, 'assembly', None)
        solve = getattr(assembly, '_last_solve', None)
    if solve is None or not getattr(solve, 'converged', False):
        return True
    residual = symmetric_residual(result, name)
    if residual is None:
        return True
    return abs(residual) > RESIDUAL_LIMIT


def _unwrap_selection(selection) -> tuple[str, str, str, str, str, str]:
    if isinstance(selection, (tuple, list)) and len(selection) >= 6:
        return tuple(str(selection[i] or '').strip() for i in range(6))  # type: ignore
    return '', '', '', '', '', ''


def _file_path_of(window) -> str:
    path = getattr(window, '_file_path', None)
    if path is None:
        return '<unsaved>'
    return str(path)


def _write_edit(window, source: str, edit: SourceEdit) -> bool:
    replace_fn = getattr(window, '_replace_feature_source', None)
    if callable(replace_fn):
        return bool(replace_fn(edit.text, label=edit.summary))
    editor = getattr(window, '_editor', None)
    writer = getattr(editor, 'replace_spans', None)
    if callable(writer):
        span = replacement_span(source, edit.text)
        if span is None:
            return True
        stack = getattr(window, '_feature_source_undo', lambda: None)()
        apply_replace_spans(
            writer, [span], label=edit.summary, source_undo=stack)
        return True
    if editor is not None and hasattr(editor, 'setText'):
        editor.setText(edit.text)
        return True
    return False


def _verify_edited_source(
    text: str, *, file_path: str = '<unsaved>', use_cache: bool = False,
):
    """Re-run the edited source with cache and checkpoints off. Restore env."""
    from kenforma.runner import KenformaRunner

    keys = (CHECKPOINT_ENV, NO_CACHE_ENV)
    present = {key: key in os.environ for key in keys}
    previous = {key: os.environ.get(key) for key in keys}
    try:
        if not use_cache:
            os.environ[CHECKPOINT_ENV] = '0'
            os.environ[NO_CACHE_ENV] = '1'
        runner = KenformaRunner()
        path = file_path or '<unsaved>'
        if path != '<unsaved>':
            return runner.run(path, source=text)
        return runner.run_source(text, path)
    finally:
        for key in keys:
            if present[key]:
                os.environ[key] = previous[key]
            else:
                os.environ.pop(key, None)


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
    return Refusal((message or '').strip() or not_written_message(
        'rebuild failed'))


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
    'CANONICAL_FACES',
    'CHECKPOINT_ENV',
    'CTX',
    'GROUP',
    'KEY',
    'KEYWORDS',
    'KEY_SYMMETRIC_MATE',
    'NEED_THREE_PARTS',
    'NO_CACHE_ENV',
    'NOT_SETTLED',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'PLANE_PART',
    'SAME_PART',
    'TITLE',
    'UNCHANGED',
    'apply_symmetric_mate_to_window',
    'bind_symmetric_mate',
    'current_assembly',
    'face_rows',
    'format_symmetric_mate_call',
    'instance_rows',
    'next_symmetric_name',
    'not_settled_message',
    'not_written_message',
    'plan_symmetric_mate',
    'preflight_symmetric_mate',
    'seed_symmetric_mate_from_selection',
    'strip_zwsp',
    'symmetric_did_not_settle',
    'symmetric_mate_command_enabled',
    'symmetric_mate_disabled_reason',
    'unchanged_message',
    'validate_symmetric_mate',
    'wrap_note_breaks',
)
