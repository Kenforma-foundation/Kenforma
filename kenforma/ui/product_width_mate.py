"""
kenforma.ui.product_width_mate
==============================
Ctrl+K Width Mate… — source adapter. No Qt.

Always appends ``asm.mate_width(...)`` after the last top-level
statement (end of the script). Preview never mutates the live
assembly; preflight is ``copy.deepcopy``. After the write, a verify
re-run of the edited source must settle the named width mate.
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


KEY = 'width_mate'
KEY_WIDTH_MATE = KEY
TITLE = 'Width Mate…'
KEYWORDS = (
    'width mate', 'width', 'mate width', 'slot', 'tab',
    'center', 'centre', 'symmetric',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Add the width mate and re-solve.'
OBJECT_NAME = 'widthMateDialog'
HOST_FALLBACK = 'asm'
CANONICAL_FACES = ('+X', '-X', '+Y', '-Y', '+Z', '-Z')
RESIDUAL_LIMIT = 1e-6
_ZWSP = '\u200b'

ASSEMBLY_ONLY = (
    'Width Mate works on an assembly. Open an assembly document first.'
)
NEED_TWO_PARTS = (
    'Width Mate needs two components that each have their own '
    'variable in the script. Insert a second part with name= and its '
    'own variable, then reopen Width Mate…'
)
SAME_PART = (
    'The slot and tab face pairs must be on different components. '
    'Choose another Tab component.'
)
SLOT_FACES = (
    'Slot face 2 must be a different face, parallel to Slot face 1.'
)
TAB_FACES = (
    'Tab face 2 must be a different face, parallel to Tab face 1.'
)
NOT_SETTLED = (
    'The width mate on {slot} ({a1} and {a2}) and {tab} ({b1} and {b2}) '
    'did not settle. The edit was rolled back. Choose two parallel, '
    'opposed faces on each component.'
)
UNCHANGED = (
    'The mate was not added: {error}. The edit was rolled back.'
)
UNCHANGED_PLANE = (
    '{slot} faces {a1} and {a2} lie in one plane. Choose two faces a '
    'distance apart. The edit was rolled back.'
)
NOT_WRITTEN = (
    'The mate was not added: {error}. Nothing was written.'
)
NOT_WRITTEN_PLANE = (
    '{slot} faces {a1} and {a2} lie in one plane. Choose two faces a '
    'distance apart. Nothing was written.'
)
NOT_WRITTEN_PARALLEL = (
    '{slot} faces {a1} and {a2} are not parallel. Choose two opposed '
    'faces. Nothing was written.'
)
ADDED_LINE = 'Added {call} at line {lineno}.'
KERNEL_PREFIX = 'Assembly.mate_width:'
_OPPOSED = {
    '+X': '-X', '-X': '+X',
    '+Y': '-Y', '-Y': '+Y',
    '+Z': '-Z', '-Z': '+Z',
}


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


def seed_width_mate_from_selection(selection):
    """Map a viewport / assembly face preselection to dialog fields.

    Faces are read oldest-first (pick order) and grouped by instance.
    The first instance becomes the Slot pair; the second becomes the
    Tab pair. Up to two faces per instance, also in pick order.
    Returns ``None`` when the selection is empty or unreadable.
    Missing faces are ``''`` so the form can keep its canonical
    ``-X`` / ``+X`` defaults for the unfilled slots.
    """
    if selection is None or isinstance(selection, (str, bytes)):
        return None
    try:
        items = list(selection)
    except TypeError:
        return None
    faces: list[tuple[str, str]] = []
    for item in items:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        inst = str(item[0] or '').strip()
        face = str(item[1] or '').strip()
        if inst and face:
            faces.append((inst, face))
    if not faces:
        return None
    order: list[str] = []
    grouped: dict[str, list[str]] = {}
    for inst, face in faces:
        if inst not in grouped:
            grouped[inst] = []
            order.append(inst)
        if face not in grouped[inst] and len(grouped[inst]) < 2:
            grouped[inst].append(face)

    def pair(inst: str) -> tuple[str, str, str]:
        got = grouped.get(inst, [])
        first = got[0] if len(got) > 0 else ''
        second = got[1] if len(got) > 1 else ''
        return inst, first, second

    inst_a, face_a1, face_a2 = pair(order[0])
    if len(order) > 1:
        inst_b, face_b1, face_b2 = pair(order[1])
    else:
        inst_b, face_b1, face_b2 = '', '', ''
    return inst_a, face_a1, face_a2, inst_b, face_b1, face_b2


def width_mate_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if len(instance_variable_map(current_source(window))) < 2:
        return NEED_TWO_PARTS
    return ''


def width_mate_command_enabled(window) -> bool:
    return not width_mate_disabled_reason(window)


def next_width_name(source: str) -> str:
    existing = set(existing_mate_names(source or ''))
    if 'width' not in existing:
        return 'width'
    n = 2
    while f'width_{n}' in existing:
        n += 1
    return f'width_{n}'


def format_width_mate_call(
    inst_a: str, face_a1: str, face_a2: str,
    inst_b: str, face_b1: str, face_b2: str,
    name: str, *, host: str = HOST_FALLBACK,
) -> str:
    """One ``host.mate_width`` call with four ``.face(...)`` refs."""
    return (
        f'{host}.mate_width({inst_a}.face({face_a1!r}), '
        f'{inst_a}.face({face_a2!r}), {inst_b}.face({face_b1!r}), '
        f'{inst_b}.face({face_b2!r}), name={name!r})'
    )


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def not_settled_message(
    inst_a: str, face_a1: str, face_a2: str,
    inst_b: str, face_b1: str, face_b2: str,
) -> str:
    return NOT_SETTLED.format(
        slot=inst_a or 'the slot', a1=face_a1 or 'face 1',
        a2=face_a2 or 'face 2', tab=inst_b or 'the tab',
        b1=face_b1 or 'face 1', b2=face_b2 or 'face 2')


def user_facing_error(error: str) -> str:
    """Kernel prefix off, trailing period off, so the wrapper has one stop."""
    text = (error or '').strip() or 'rebuild failed'
    if text.startswith(KERNEL_PREFIX):
        text = text[len(KERNEL_PREFIX):].lstrip()
    return text.rstrip('.')


def _pair_faces(error: str, face_a1: str, face_a2: str) -> tuple[str, str]:
    raw = error or ''
    if "'-X'" in raw and "'+X'" in raw:
        return '-X', '+X'
    if face_a1 and face_a2:
        return face_a1, face_a2
    return 'face 1', 'face 2'


def unchanged_message(
    error: str, *, inst_a='', face_a1='', face_a2='',
    inst_b='', face_b1='', face_b2='',
) -> str:
    raw = error or ''
    if 'lie in one plane' in raw:
        a1, a2 = _pair_faces(raw, face_a1, face_a2)
        return UNCHANGED_PLANE.format(
            slot=inst_a or 'Slot', a1=a1, a2=a2)
    return UNCHANGED.format(error=user_facing_error(error))


def not_written_message(
    error: str, *, inst_a='', face_a1='', face_a2='',
    inst_b='', face_b1='', face_b2='',
) -> str:
    raw = error or ''
    if 'lie in one plane' in raw:
        a1, a2 = _pair_faces(raw, face_a1, face_a2)
        return NOT_WRITTEN_PLANE.format(
            slot=inst_a or 'Slot', a1=a1, a2=a2)
    if 'are not parallel' in raw:
        a1, a2 = _pair_faces(raw, face_a1, face_a2)
        return NOT_WRITTEN_PARALLEL.format(
            slot=inst_a or 'Slot', a1=a1, a2=a2)
    return NOT_WRITTEN.format(error=user_facing_error(error))


def strip_zwsp(text: str) -> str:
    return (text or '').replace(_ZWSP, '')


def wrap_note_breaks(text: str) -> str:
    """ZWSP so a quoted ``mate_width`` call or a long instance name can wrap."""
    clean = strip_zwsp(text or '')
    if 'mate_width(' in clean:
        return clean.replace('mate_width(', 'mate_width(' + _ZWSP)
    return clean


def format_exception(exc: BaseException) -> str:
    text = str(exc).strip()
    return text or exc.__class__.__name__


def _opposed_pair(face_1: str | None, face_2: str | None) -> bool:
    a = (face_1 or '').strip()
    b = (face_2 or '').strip()
    return bool(a) and bool(b) and _OPPOSED.get(a) == b


def validate_width_mate(
    *,
    inst_a: str,
    inst_b: str,
    face_a1: str | None = None,
    face_a2: str | None = None,
    face_b1: str | None = None,
    face_b2: str | None = None,
    assembly=None,
) -> str:
    """Live-dialog / Qt-free refusal, or ``''`` when OK may write."""
    if (inst_a or '').strip() and (inst_a or '').strip() == (inst_b or '').strip():
        return SAME_PART
    if (face_a1 or '').strip() and (face_a2 or '').strip() and not _opposed_pair(
            face_a1, face_a2):
        return SLOT_FACES
    if (face_b1 or '').strip() and (face_b2 or '').strip() and not _opposed_pair(
            face_b1, face_b2):
        return TAB_FACES
    return ''


def preflight_width_mate(
    assembly, inst_a: str, face_a1: str, face_a2: str,
    inst_b: str, face_b1: str, face_b2: str, name: str,
) -> str:
    """Empty when deepcopy + ``mate_width`` + ``solve_assembly`` runs.

    Pure Python on a copy. Must not import ``kenforma.export``.
    """
    if assembly is None:
        return 'the assembly is missing'
    try:
        clone = copy.deepcopy(assembly)
        a = clone.get_instance(inst_a)
        b = clone.get_instance(inst_b)
        clone.mate_width(
            a.face(face_a1), a.face(face_a2),
            b.face(face_b1), b.face(face_b2),
            name=name,
        )
        from kenforma.assembly.solver import solve_assembly
        solve_assembly(clone)
    except Exception as exc:
        return format_exception(exc)
    return ''


def plan_width_mate(
    source: str, inst_a: str, face_a1: str, face_a2: str,
    inst_b: str, face_b1: str, face_b2: str,
) -> 'SourceEdit | Refusal':
    """Append ``host.mate_width`` after the last top-level statement."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    variables = instance_variables(tree)
    var_a = variables.get(inst_a)
    var_b = variables.get(inst_b)
    if not var_a or not var_b:
        return _refuse(NEED_TWO_PARTS)
    host = _assembly_name(tree) or HOST_FALLBACK
    name = next_width_name(source)
    call = format_width_mate_call(
        var_a, face_a1, face_a2, var_b, face_b1, face_b2, name, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_width_mate_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        refused = _refuse(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    inst_a, face_a1, face_a2, inst_b, face_b1, face_b2 = _unwrap_selection(
        selection)
    source = current_source(window)
    note = validate_width_mate(
        inst_a=inst_a, inst_b=inst_b,
        face_a1=face_a1, face_a2=face_a2,
        face_b1=face_b1, face_b2=face_b2)
    if note:
        refused = _refuse(note)
        _show_window_error(window, refused)
        return refused
    if len(instance_variable_map(source)) < 2:
        refused = _refuse(NEED_TWO_PARTS)
        _show_window_error(window, refused)
        return refused
    edit = plan_width_mate(
        source, inst_a, face_a1, face_a2, inst_b, face_b1, face_b2)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    name = next_width_name(source)
    assembly = current_assembly(window)
    try:
        pre = preflight_width_mate(
            assembly, inst_a, face_a1, face_a2,
            inst_b, face_b1, face_b2, name)
    except Exception as exc:
        refused = _refuse(not_written_message(
            format_exception(exc),
            inst_a=inst_a, face_a1=face_a1, face_a2=face_a2,
            inst_b=inst_b, face_b1=face_b1, face_b2=face_b2))
        _show_window_error(window, refused)
        return refused
    if pre:
        refused = _refuse(not_written_message(
            pre, inst_a=inst_a, face_a1=face_a1, face_a2=face_a2,
            inst_b=inst_b, face_b1=face_b1, face_b2=face_b2))
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    wrote = _write_edit(window, source, edit)
    if not wrote:
        refused = _refuse(not_written_message('the editor rejected the write'))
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
            unchanged_message(
                outcome.message, inst_a=inst_a, face_a1=face_a1,
                face_a2=face_a2, inst_b=inst_b, face_b1=face_b1,
                face_b2=face_b2),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=False)
    except Exception as exc:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(
                format_exception(exc), inst_a=inst_a, face_a1=face_a1,
                face_a2=face_a2, inst_b=inst_b, face_b1=face_b1,
                face_b2=face_b2))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(
                error, inst_a=inst_a, face_a1=face_a1, face_a2=face_a2,
                inst_b=inst_b, face_b1=face_b1, face_b2=face_b2))
    if width_did_not_settle(verified, name):
        return _roll_back(
            window, source, edit, prior_dirty,
            not_settled_message(
                inst_a, face_a1, face_a2, inst_b, face_b1, face_b2))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_width_mate(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            dialog_parent, open_clear_dialog,
        )
        from kenforma.ui.product_width_mate_dialog import WidthMateDialog

        reason = width_mate_disabled_reason(window)
        dialog = WidthMateDialog(
            dialog_parent(window), window=window)
        if window is not None:
            window._width_mate_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def width_residual(result, name: str):
    """Named width residual on a verify ``RunResult``, or ``None``."""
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


def width_did_not_settle(result, name: str) -> bool:
    """True when verify must refuse: not converged, or residual too large."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        assembly = getattr(result, 'assembly', None)
        solve = getattr(assembly, '_last_solve', None)
    if solve is None or not getattr(solve, 'converged', False):
        return True
    residual = width_residual(result, name)
    if residual is None:
        return True
    return residual > RESIDUAL_LIMIT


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
    'KEY_WIDTH_MATE',
    'NEED_TWO_PARTS',
    'NO_CACHE_ENV',
    'NOT_SETTLED',
    'NOT_WRITTEN',
    'NOT_WRITTEN_PARALLEL',
    'NOT_WRITTEN_PLANE',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'SAME_PART',
    'SLOT_FACES',
    'TAB_FACES',
    'TITLE',
    'UNCHANGED',
    'UNCHANGED_PLANE',
    'apply_width_mate_to_window',
    'bind_width_mate',
    'current_assembly',
    'face_rows',
    'format_width_mate_call',
    'instance_rows',
    'next_width_name',
    'not_written_message',
    'plan_width_mate',
    'preflight_width_mate',
    'seed_width_mate_from_selection',
    'strip_zwsp',
    'validate_width_mate',
    'width_mate_command_enabled',
    'width_mate_disabled_reason',
    'wrap_note_breaks',
)
