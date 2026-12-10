"""
kenforma.ui.product_delete_body
===============================
Ctrl+K Delete Whole Body… — spec, validation, emit.

No Qt. The dialog collects a :class:`DeleteBodySpec`: one live body
name from ``Part.named_bodies()`` (seeded from the body the first
viewport pick lies on) and an optional feature name. This module runs
the real ``Part.delete_body`` on a copy of the last-run part (its
call-time check refuses an unknown body or the only body, in the
kernel's own words), then writes one ``part.delete_body`` line through
the existing editor undo path. A later rebuild error rolls the write
back. A name another feature already holds is a warning, not a
refusal: the kernel only warns.
"""

from __future__ import annotations

import copy
import re
import warnings
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)


KEY_DELETE_BODY = 'delete_body'
TITLE_DELETE_BODY = 'Delete Whole Body\u2026'
DELETE_BODY_KEYWORDS = (
    'delete body', 'body delete', 'drop body',
    'delete whole body', 'delete solid body',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so its bodies are known.'
NEED_ONE = 'Add a solid body first.'
NEED_BODY = 'Pick the body to delete.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to delete a body from. '
    'Body deletes belong in the part file.'
)

FIELD_BODY = 'body'
FIELD_NAME = 'name'

# The kernel prefixes refusals with the feature name ("'Del': ...").
_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")


@dataclass(frozen=True)
class DeleteBodySpec:
    """What Delete Whole Body… will write."""

    body: str
    name: str = ''


# -- options and seed ------------------------------------------------------

def live_body_names(part) -> tuple:
    """``Part.named_bodies()`` in feature order (no OpenCASCADE)."""
    if part is None:
        return ()
    from kenforma.part.multibody import named_bodies
    try:
        return tuple(str(n) for n in named_bodies(part) if n)
    except Exception:
        return ()


def _body_for_ident(ident: str, names) -> str:
    """The listed body a picked face or edge identifier belongs to."""
    text = str(ident or '').strip()
    best = ''
    for name in names:
        if (text == name or text.startswith(name + '.')) \
                and len(name) > len(best):
            best = name
    return best


def seed_body_index(names, window) -> int:
    """Index of the body the first listed pick lies on, else 0."""
    from kenforma.ui.product_vent import selected_face_identifiers

    names = tuple(names)
    if not names:
        return -1
    for ident in selected_face_identifiers(window):
        body = _body_for_ident(ident, names)
        if body:
            return names.index(body)
    return 0


def delete_body_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return NEED_RUN
    names = live_body_names(part)
    if not names:
        return NEED_ONE
    if len(names) == 1:
        from kenforma.part.multibody import ONLY_BODY
        return plain_copy(ONLY_BODY.format(body=names[0]))
    return ''


def delete_body_command_enabled(window) -> bool:
    return delete_body_disabled_reason(window) == ''


# -- validation ------------------------------------------------------------

def validate_delete_body_input(*, body: str = '', name: str = '',
                               part=None) -> tuple:
    """``(spec, error, field)``. No OpenCASCADE.

    A duplicate name is a warning in ``error`` with a spec so OK stays
    enabled: ``Part.delete_body`` only warns. ``field`` is empty then.
    """
    body = str(body or '').strip()
    if not body:
        return None, NEED_BODY, FIELD_BODY
    spec = DeleteBodySpec(body=body, name=str(name or '').strip())
    return spec, duplicate_name_note(part, spec.name), ''


def duplicate_name_note(part, name: str) -> str:
    from kenforma.ui.product_name_warning import (
        duplicate_name_note as shared_note,
    )
    return shared_note(part, [name], noun='feature')


def plain_copy(exc) -> str:
    """Kernel message without the ``'<feature>': `` prefix or API names."""
    text = '' if exc is None else str(exc).strip()
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    for api in ('Part.delete_body: ', 'Part.delete_body '):
        if text.startswith(api):
            rest = text[len(api):]
            word = rest.split(' ', 1)[0]
            text = rest if word in ('body', 'cannot', 'needs') \
                else 'Delete Whole Body ' + rest
            break
    text = text.replace('Part.delete_body', 'Delete Whole Body')
    return text[:1].upper() + text[1:]


def remaining_bodies(names, body: str) -> tuple:
    return tuple(n for n in names if n != body)


def preflight_delete_body(part, spec) -> str:
    """Refusal from the real call on a copy, or ``''``."""
    if spec is None:
        return UNCHANGED
    if part is None:
        return NEED_RUN
    try:
        host = copy.deepcopy(part)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            host.delete_body(spec.body, name=spec.name or None)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED
    return ''


# -- source ----------------------------------------------------------------

def format_delete_body_call(owner: str, spec: DeleteBodySpec) -> str:
    args = [repr(spec.body)]
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{owner}.delete_body(' + ', '.join(args) + ')'


def apply_delete_body(source: str, spec: DeleteBodySpec, *, part=None,
                      check: bool = True):
    """One delete line after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal = preflight_delete_body(part, spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)
    lines = source.splitlines()
    lines.insert(after, format_delete_body_call(owner, spec))
    return SourceEdit(
        text=_join(source, lines),
        call_line=after + 1,
        summary=f'Delete body {spec.body}',
        base=source,
    )


def apply_delete_body_to_window(window, spec: DeleteBodySpec, *,
                                check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_delete_body(source, spec, part=part, check=check)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn) or not replace_fn(
            edit.text, label=edit.summary):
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
        try:
            roll_back_edit(window, source, edit.text,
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


def bind_delete_body(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_delete_body_dialog import (
            open_delete_body_dialog,
        )
        open_delete_body_dialog(window)
    return _run


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL', 'DELETE_BODY_KEYWORDS', 'DeleteBodySpec',
    'FIELD_BODY', 'FIELD_NAME', 'KEY_DELETE_BODY', 'NEED_BODY',
    'NEED_ONE', 'NEED_RUN', 'NO_PART', 'TITLE_DELETE_BODY', 'UNCHANGED',
    'apply_delete_body', 'apply_delete_body_to_window', 'bind_delete_body',
    'delete_body_command_enabled', 'delete_body_disabled_reason',
    'duplicate_name_note', 'format_delete_body_call', 'live_body_names',
    'plain_copy', 'preflight_delete_body', 'remaining_bodies',
    'seed_body_index', 'validate_delete_body_input',
)
