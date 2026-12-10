"""
kenforma.ui.product_move_body
=============================
Ctrl+K Move/Copy Body… — spec, validation, emit.

No Qt. The dialog collects a :class:`MoveBodySpec`: one live body name
from ``Part.named_bodies()`` (seeded from the body the first viewport
pick lies on), a translation in the document's length unit, a rotation
in degrees about the world origin (``R = Rx·Ry·Rz``, applied before the
translation, as ``Part.move_body`` builds it), a Copy flag and an
optional name. This module runs the real ``Part.move_body`` on a copy
of the last-run part (its call-time check refuses an unknown body in
the kernel's own words), then writes one ``part.move_body`` line
through the existing editor undo path. Only non-zero arguments are
written. A later rebuild error rolls the write back.

Two refusals are the form's own: an all-zero move (the kernel accepts
it, but it changes nothing) and a copy named like a live body (the
build would silently replace that body with the copy).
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
from kenforma.ui.product_pipe_run import (
    _q,
    file_unit,
    parse_number,
    unit_label,
)


KEY_MOVE_BODY = 'move_body'
TITLE_MOVE_BODY = 'Move/Copy Body\u2026'
MOVE_BODY_KEYWORDS = (
    'move body', 'copy body', 'rotate body', 'translate body',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so its bodies are known.'
NEED_ONE = 'Add a solid body first.'
NEED_BODY = 'Pick the body to move.'
NEED_MOVE = 'Type a move or a rotation. All six values are 0.'
NOT_NUMBER = '{label} must be a number{unit}.'
COPY_NAME_TAKEN = (
    "A body is already named '{name}'. Give the copy another name, "
    "or the copy would replace that body."
)
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to move a body in. '
    'Body moves belong in the part file.'
)

FIELD_BODY = 'body'
FIELD_NAME = 'name'
TRANSLATE_FIELDS = ('tx', 'ty', 'tz')
ROTATE_FIELDS = ('rx', 'ry', 'rz')
FIELD_LABELS = {
    'tx': 'Move X', 'ty': 'Move Y', 'tz': 'Move Z',
    'rx': 'Rotate about X', 'ry': 'Rotate about Y', 'rz': 'Rotate about Z',
}

# The kernel prefixes refusals with the feature name ("'Move': ...").
_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")


@dataclass(frozen=True)
class MoveBodySpec:
    """What Move/Copy Body… will write."""

    body: str
    translate: tuple = (0.0, 0.0, 0.0)
    rotate: tuple = (0.0, 0.0, 0.0)
    copy: bool = False
    name: str = ''
    unit: str = 'mm'

    @property
    def moves(self) -> bool:
        return any(float(v) != 0.0 for v in self.translate)

    @property
    def turns(self) -> bool:
        return any(float(v) != 0.0 for v in self.rotate)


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


def move_body_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return NEED_RUN
    if not live_body_names(part):
        return NEED_ONE
    return ''


def move_body_command_enabled(window) -> bool:
    return move_body_disabled_reason(window) == ''


def window_unit(window) -> str:
    return file_unit(window) if window is not None else 'mm'


# -- validation ------------------------------------------------------------

def parse_value(text, field: str, unit: str):
    """``(value, error)``. Blank is 0; anything else must be finite."""
    raw = str(text or '').strip()
    if not raw:
        return 0.0, ''
    value = parse_number(raw)
    if value is None:
        suffix = (' in degrees' if field in ROTATE_FIELDS
                  else f' in {unit_label(unit)}')
        return None, NOT_NUMBER.format(label=FIELD_LABELS[field],
                                       unit=suffix)
    return float(value) + 0.0, ''


def validate_move_body_input(*, body: str = '', values=None,
                             copy: bool = False, name: str = '',
                             unit: str = 'mm', names=(),
                             part=None) -> tuple:
    """``(spec, error, field)``. No OpenCASCADE.

    ``values`` maps ``tx ty tz rx ry rz`` to typed text (blank is 0).
    A duplicate feature name is a warning in ``error`` with a spec so OK
    stays enabled (``Part.move_body`` only warns); ``field`` is empty
    then.
    """
    body = str(body or '').strip()
    if not body:
        return None, NEED_BODY, FIELD_BODY
    values = dict(values or {})
    parsed = {}
    for field in TRANSLATE_FIELDS + ROTATE_FIELDS:
        value, error = parse_value(values.get(field, ''), field, unit)
        if error:
            return None, error, field
        parsed[field] = value
    spec = MoveBodySpec(
        body=body,
        translate=tuple(parsed[f] for f in TRANSLATE_FIELDS),
        rotate=tuple(parsed[f] for f in ROTATE_FIELDS),
        copy=bool(copy),
        name=str(name or '').strip(),
        unit=unit or 'mm',
    )
    if not (spec.moves or spec.turns):
        return None, NEED_MOVE, ''
    if spec.copy and spec.name and spec.name in tuple(names):
        return None, COPY_NAME_TAKEN.format(name=spec.name), FIELD_NAME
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
    for api in ('Part.move_body: ', 'Part.move_body '):
        if text.startswith(api):
            rest = text[len(api):]
            word = rest.split(' ', 1)[0]
            text = rest if word in ('body', 'cannot', 'needs') \
                else 'Move/Copy Body ' + rest
            break
    text = text.replace('Part.move_body', 'Move/Copy Body')
    return text[:1].upper() + text[1:]


def _quantities(spec: MoveBodySpec):
    from kenforma.units import Q_
    unit = spec.unit or 'mm'
    unit = 'meter' if unit == 'm' else ('inch' if unit == 'in' else unit)
    translate = tuple(Q_(float(v), unit) for v in spec.translate)
    rotate = tuple(Q_(float(v), 'degree') for v in spec.rotate)
    return translate, rotate


def preflight_move_body(part, spec) -> tuple:
    """``(refusal, feature_name)`` from the real call on a copy.

    ``feature_name`` is the name the kernel gives the feature (and the
    copy body), so the note can say what a blank Name becomes.
    """
    if spec is None:
        return UNCHANGED, ''
    if part is None:
        return NEED_RUN, ''
    translate, rotate = _quantities(spec)
    try:
        host = copy.deepcopy(part)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            node = host.move_body(
                spec.body,
                translate=translate if spec.moves else None,
                rotate=rotate if spec.turns else None,
                copy=spec.copy, name=spec.name or None)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED, ''
    return '', str(getattr(node, 'name', '') or spec.name)


# -- source ----------------------------------------------------------------

def format_move_body_call(owner: str, spec: MoveBodySpec, *,
                          length: str = 'mm', angle: str = 'degree',
                          source: str = '') -> str:
    """``owner.move_body(body[, translate=...][, rotate=...][, copy=True]
    [, name=...])``. Only non-zero triples are written."""
    args = [repr(spec.body)]
    if spec.moves:
        args.append('translate=(' + ', '.join(
            _q(v, length, source) for v in spec.translate) + ')')
    if spec.turns:
        args.append('rotate=(' + ', '.join(
            _q(v, angle, source) for v in spec.rotate) + ')')
    if spec.copy:
        args.append('copy=True')
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{owner}.move_body(' + ', '.join(args) + ')'


def apply_move_body(source: str, spec: MoveBodySpec, *, part=None,
                    check: bool = True):
    """One move line after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_angle_unit, _ensure_length_unit, _join, _parse,
        _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal, _name = preflight_move_body(part, spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
    original = source
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    if _part_name(tree) is None:
        return Refusal(NO_PART)
    text = source
    length, angle = spec.unit or 'mm', 'degree'
    if spec.moves:
        length, text, tree = _ensure_length_unit(text, tree)
        if isinstance(length, Refusal):
            return length
        if tree is None or isinstance(tree, Refusal):
            tree = _parse(text)
            if isinstance(tree, Refusal):
                return tree
    if spec.turns:
        angle, text, tree = _ensure_angle_unit(text, tree)
        if isinstance(angle, Refusal):
            return angle
        if tree is None or isinstance(tree, Refusal):
            tree = _parse(text)
            if isinstance(tree, Refusal):
                return tree
    owner = _part_name(tree) or 'part'
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)
    lines = text.splitlines()
    lines.insert(after, format_move_body_call(
        owner, spec, length=length, angle=angle, source=text))
    verb = 'Copy' if spec.copy else 'Move'
    return SourceEdit(
        text=_join(text, lines),
        call_line=after + 1,
        summary=f'{verb} body {spec.body}',
        base=original,
    )


def apply_move_body_to_window(window, spec: MoveBodySpec, *,
                              check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_move_body(source, spec, part=part, check=check)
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


def bind_move_body(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_move_body_dialog import open_move_body_dialog
        open_move_body_dialog(window)
    return _run


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL', 'COPY_NAME_TAKEN', 'FIELD_BODY', 'FIELD_LABELS',
    'FIELD_NAME', 'KEY_MOVE_BODY', 'MOVE_BODY_KEYWORDS', 'MoveBodySpec',
    'NEED_BODY', 'NEED_MOVE', 'NEED_ONE', 'NEED_RUN', 'NOT_NUMBER',
    'NO_PART', 'ROTATE_FIELDS', 'TITLE_MOVE_BODY', 'TRANSLATE_FIELDS',
    'UNCHANGED', 'apply_move_body', 'apply_move_body_to_window',
    'bind_move_body', 'duplicate_name_note', 'format_move_body_call',
    'live_body_names', 'move_body_command_enabled',
    'move_body_disabled_reason', 'parse_value', 'plain_copy',
    'preflight_move_body', 'seed_body_index', 'validate_move_body_input',
    'window_unit',
)
