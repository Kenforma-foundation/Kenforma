"""
kenforma.ui.product_surface_trim
================================
Ctrl+K Trim Surface… — spec, validation, emit.

No Qt. The dialog collects a :class:`SurfaceTrimSpec`: the surface body
to trim, a planar surface body as the tool, and a typed keep point in
the document's length unit. This module runs the real
``Part.surface_trim`` on a copy of the last-run part (its call-time
OpenCASCADE check refuses a miss, a touch, a keep point off the surface
or on the cut, in the kernel's own words), then writes one
``part.surface_trim`` line through the existing editor undo path. A
later rebuild error rolls the write back. A name another feature
already holds is a warning, not a refusal: the kernel only warns.
"""

from __future__ import annotations

import copy
import math
import re
import warnings
from dataclasses import dataclass
from typing import Optional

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


KEY_SURFACE_TRIM = 'surface_trim'
TITLE_SURFACE_TRIM = 'Trim Surface\u2026'
SURFACE_TRIM_KEYWORDS = (
    'trim surface', 'surface trim', 'split surface', 'cut surface',
    'surface', 'trim',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so its surface bodies are known.'
NEED_TWO = ('Add two surface bodies first: the surface to trim and a '
            'planar surface to trim it with.')
NEED_TARGET = 'Pick the surface to trim.'
NEED_TOOL = 'Pick a tool other than the surface.'
KEEP_INVALID = 'Keep {axis} must be a number in {unit}.'
KEEP_FROM_PICK = 'From pick on {face}'
KEEP_TYPED = 'Typed'
KEEP_PICK_OFF = (
    'The point picked on {face} ({x}, {y}, {z}) {unit} is not on '
    '{target}. Pick a face of {target} in the viewport and reopen Trim '
    'Surface\u2026, or type a point on the piece to keep.')
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to add a surface trim to. '
    'Surface trims belong in the part file.'
)

FIELD_TARGET = 'target'
FIELD_TOOL = 'tool'
FIELD_KEEP = 'keep'
FIELD_NAME = 'name'

_AXES = ('X', 'Y', 'Z')
_CONSUMING_KINDS = frozenset({'surface_trim', 'surface_extend'})
# The kernel prefixes refusals with the feature name ("'Trim': ...").
_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")


@dataclass(frozen=True)
class SurfaceTrimSpec:
    """What Trim Surface… will write. ``keep`` is in ``unit``."""

    target: str
    tool: str
    keep: tuple
    unit: str = 'mm'
    name: str = ''


# -- options and seed ------------------------------------------------------

def surface_body_names(part) -> tuple:
    """Live surface bodies in feature order; consumed ones are left out.

    A body that a later trim or extend took as its ``surface`` is
    consumed by the kernel, so it is not offered again.
    """
    if part is None:
        return ()
    from kenforma.part.surfaces import BODY_KIND_SURFACE
    features = list(getattr(part, '_features', None) or ())
    consumed = set()
    for node in features:
        params = getattr(node, 'params', None) or {}
        if getattr(node, 'kind', '') in _CONSUMING_KINDS:
            used = params.get('surface')
            if isinstance(used, str):
                consumed.add(used)
    out = []
    for node in features:
        params = getattr(node, 'params', None) or {}
        name = str(getattr(node, 'name', '') or '')
        if (name and params.get('body_kind') == BODY_KIND_SURFACE
                and name not in consumed and name not in out):
            out.append(name)
    return tuple(out)


def _body_for_ident(ident: str, names) -> str:
    """The listed body a picked face or edge identifier belongs to."""
    text = str(ident or '').strip()
    best = ''
    for name in names:
        if (text == name or text.startswith(name + '.')) \
                and len(name) > len(best):
            best = name
    return best


def last_face_hit(window):
    """``(face, point_si)`` of the viewport's last face click, else None.

    Only a click whose face (or an edge of it) is still in the real
    ``window.selection`` counts, so a stale pick is never reused.
    """
    from kenforma.ui.product_vent import selected_face_identifiers

    viewport = getattr(window, '_viewport', None)
    last = getattr(viewport, '_last_pick_result', None)
    face = getattr(last, 'face', None)
    point = getattr(last, 'point', None)
    if not face or point is None:
        return None
    try:
        point = tuple(float(c) for c in point)
    except (TypeError, ValueError):
        return None
    if len(point) != 3 or not all(math.isfinite(c) for c in point):
        return None
    face = str(face)
    for ident in selected_face_identifiers(window):
        if ident == face or ident.startswith(face + '.edge_'):
            return face, point
    return None


def keep_seed(window, unit: str = 'mm'):
    """``(face, (x, y, z))`` in ``unit`` from the last face click, or None."""
    from kenforma.units import Q_
    hit = last_face_hit(window)
    if hit is None:
        return None
    face, point = hit
    name = unit or 'mm'
    name = 'meter' if name == 'm' else ('inch' if name == 'in' else name)
    values = tuple(
        round(float(Q_(c, 'meter').to(name).magnitude), 6) + 0.0
        for c in point)
    return face, values


def keep_text(value: float) -> str:
    """A seeded keep coordinate as field text."""
    return f'{float(value):.10g}'


def picked_keep_off_copy(face: str, point, target: str, unit: str) -> str:
    x, y, z = (keep_text(v) for v in point)
    return KEEP_PICK_OFF.format(
        face=face, x=x, y=y, z=z, unit=unit_label(unit), target=target)


def is_keep_off_refusal(text: str) -> bool:
    low = str(text or '').lower()
    return low.startswith('keep point') and ' is not on ' in low


def seed_trim_indices(names, window) -> tuple:
    """``(target, tool)`` indices from the real ``window.selection``.

    The first picked surface body is the target and the next different
    one the tool, so a non-first body is preselected. With nothing
    picked the target is the first body and the tool the next one.
    """
    from kenforma.ui.product_vent import selected_face_identifiers

    names = tuple(names)
    picked = []
    for ident in selected_face_identifiers(window):
        body = _body_for_ident(ident, names)
        if body and body not in picked:
            picked.append(body)
    target = names.index(picked[0]) if picked else 0
    if len(picked) > 1:
        tool = names.index(picked[1])
    else:
        tool = next((i for i in range(len(names)) if i != target), -1)
    return target, tool


def surface_trim_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return NEED_RUN
    if len(surface_body_names(part)) < 2:
        return NEED_TWO
    return ''


def surface_trim_command_enabled(window) -> bool:
    return surface_trim_disabled_reason(window) == ''


# -- validation ------------------------------------------------------------

def parse_keep(texts, unit: str):
    """``(point, error, axis_index)``. Every axis must be a number."""
    values = []
    for i, text in enumerate(tuple(texts)[:3]):
        value = parse_number(text)
        if value is None:
            return None, KEEP_INVALID.format(
                axis=_AXES[i], unit=unit_label(unit)), i
        values.append(value)
    if len(values) != 3:
        return None, KEEP_INVALID.format(
            axis=_AXES[len(values)], unit=unit_label(unit)), len(values)
    return tuple(values), '', -1


def validate_surface_trim_input(
    *,
    target: str = '',
    tool: str = '',
    keep=('', '', ''),
    unit: str = 'mm',
    name: str = '',
    part=None,
) -> tuple:
    """``(spec, error, field)``. No OpenCASCADE.

    A duplicate name is a warning in ``error`` with a spec so OK stays
    enabled: ``Part.surface_trim`` only warns. ``field`` is empty then.
    """
    target = str(target or '').strip()
    tool = str(tool or '').strip()
    if not target:
        return None, NEED_TARGET, FIELD_TARGET
    if not tool or tool == target:
        return None, NEED_TOOL, FIELD_TOOL
    point, error, _axis = parse_keep(keep, unit)
    if point is None:
        return None, error, FIELD_KEEP
    spec = SurfaceTrimSpec(
        target=target, tool=tool, keep=point, unit=unit or 'mm',
        name=str(name or '').strip())
    return spec, duplicate_name_note(part, spec.name), ''


def duplicate_name_note(part, name: str) -> str:
    from kenforma.ui.product_name_warning import (
        duplicate_name_note as shared_note,
    )
    return shared_note(part, [name], noun='surface')


def plain_copy(exc) -> str:
    """Kernel message without the leading ``'<feature>': `` prefix."""
    text = '' if exc is None else str(exc).strip()
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    for api in ('Part.surface_trim ', 'surface_trim '):
        if text.startswith(api):
            rest = text[len(api):]
            word = rest.split(' ', 1)[0]
            if word in ('surface', 'tool', 'keep', 'kept'):
                text = rest
            elif word == 'cannot':
                text = 'A trim ' + rest
            else:
                text = 'Trimming ' + rest
            break
    return text[:1].upper() + text[1:]


def _occ_available() -> bool:
    try:
        import OCC.Core.BRepAlgoAPI  # noqa: F401
    except Exception:
        return False
    return True


def _keep_quantities(spec: SurfaceTrimSpec):
    from kenforma.units import Q_
    unit = spec.unit or 'mm'
    unit = 'meter' if unit == 'm' else ('inch' if unit == 'in' else unit)
    return tuple(Q_(float(v), unit) for v in spec.keep)


def preflight_surface_trim_checked(part, spec) -> tuple:
    """``(refusal, checked)`` from the real call on a copy.

    ``checked`` is False without OpenCASCADE: the kernel then accepts
    the call and only the build can refuse it.
    """
    if spec is None:
        return UNCHANGED, True
    if part is None:
        return NEED_RUN, True
    try:
        host = copy.deepcopy(part)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            host.surface_trim(
                spec.target, spec.tool, keep=_keep_quantities(spec),
                name=spec.name or None)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED, True
    return '', _occ_available()


# -- source ----------------------------------------------------------------

def format_surface_trim_call(owner: str, spec: SurfaceTrimSpec,
                             source: str = '') -> str:
    unit = spec.unit or 'mm'
    keep = ', '.join(_q(v, unit, source) for v in spec.keep)
    args = [repr(spec.target), repr(spec.tool), f'keep=({keep})']
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{owner}.surface_trim(' + ', '.join(args) + ')'


def apply_surface_trim(source: str, spec: SurfaceTrimSpec, *, part=None,
                       check: bool = True):
    """One trim line after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_length_unit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal, _checked = preflight_surface_trim_checked(part, spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
    original = source
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    if _part_name(tree) is None:
        return Refusal(NO_PART)
    unit, text, tree = _ensure_length_unit(source, tree)
    if isinstance(unit, Refusal):
        return unit
    if tree is None or isinstance(tree, Refusal):
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
    owner = _part_name(tree) or 'part'
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)
    lines = text.splitlines()
    lines.insert(after, format_surface_trim_call(owner, spec, text))
    return SourceEdit(
        text=_join(text, lines),
        call_line=after + 1,
        summary=f'Trim surface {spec.target}',
        base=original,
    )


def apply_surface_trim_to_window(window, spec: SurfaceTrimSpec, *,
                                 check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_surface_trim(source, spec, part=part, check=check)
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


def bind_surface_trim(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_surface_trim_dialog import (
            open_surface_trim_dialog,
        )
        open_surface_trim_dialog(window)
    return _run


def window_unit(window) -> str:
    return file_unit(window) if window is not None else 'mm'


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL', 'FIELD_KEEP', 'FIELD_NAME', 'FIELD_TARGET',
    'FIELD_TOOL', 'KEEP_FROM_PICK', 'KEEP_INVALID', 'KEEP_PICK_OFF',
    'KEEP_TYPED', 'is_keep_off_refusal', 'keep_seed', 'keep_text',
    'last_face_hit', 'picked_keep_off_copy', 'KEY_SURFACE_TRIM', 'NEED_RUN',
    'NEED_TARGET', 'NEED_TOOL', 'NEED_TWO', 'NO_PART',
    'SURFACE_TRIM_KEYWORDS', 'SurfaceTrimSpec', 'TITLE_SURFACE_TRIM',
    'UNCHANGED', 'apply_surface_trim', 'apply_surface_trim_to_window',
    'bind_surface_trim', 'duplicate_name_note', 'format_surface_trim_call',
    'parse_keep', 'plain_copy', 'preflight_surface_trim_checked',
    'seed_trim_indices', 'surface_body_names',
    'surface_trim_command_enabled', 'surface_trim_disabled_reason',
    'validate_surface_trim_input', 'window_unit',
)
