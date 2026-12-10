"""
kenforma.ui.product_surface_extend
==================================
Ctrl+K Extend Surface… — spec, validation, emit.

No Qt. The dialog collects a :class:`SurfaceExtendSpec`: the surface
body to extend, the free straight edges picked on it in the viewport
(``<face>.edge_<N>`` from the real ``window.selection``) and a typed
distance in the document's length unit. This module runs the real
``Part.surface_extend`` on a copy of the last-run part (its call-time
check refuses a shared edge, a curved face or edge, two edges on one
face, in the kernel's own words), then writes one
``part.surface_extend`` line through the existing editor undo path. A
later rebuild error rolls the write back. A name another feature
already holds is a warning, not a refusal: the kernel only warns.
"""

from __future__ import annotations

import copy
import math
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


KEY_SURFACE_EXTEND = 'surface_extend'
TITLE_SURFACE_EXTEND = 'Extend Surface\u2026'
SURFACE_EXTEND_KEYWORDS = (
    'extend surface', 'surface extend', 'grow surface',
    'lengthen surface', 'surface', 'extend',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so its surface bodies are known.'
NEED_ONE = 'Add a surface body first.'
NEED_SURFACE = 'Pick the surface to extend.'
NEED_EDGE = (
    'Pick one free straight edge on {surface} in the viewport, then '
    'reopen Extend Surface.')
IGNORED = 'Ignored: {reason}'
IGNORED_OTHER_BODY = '{edge!r} is on {body}, not {surface}.'
IGNORED_NO_BODY = '{edge!r} is not on a surface body.'
IGNORED_SAME_FACE = (
    '{edge!r} is a second edge of {face!r}. Extend takes one edge per face.')
DISTANCE_INVALID = 'Distance must be a number in {unit}.'
DISTANCE_NONPOSITIVE = 'Distance must be more than 0 {unit}.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to add a surface extend to. '
    'Surface extends belong in the part file.'
)

FIELD_SURFACE = 'surface'
FIELD_EDGES = 'edges'
FIELD_DISTANCE = 'distance'
FIELD_NAME = 'name'

_CONSUMING_KINDS = frozenset({'surface_trim', 'surface_extend'})
# The kernel prefixes refusals with the feature name ("'Ext': ...").
_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")


@dataclass(frozen=True)
class SurfaceExtendSpec:
    """What Extend Surface… will write. ``distance`` is in ``unit``."""

    surface: str
    edges: tuple
    distance: float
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


def picked_edges(window) -> tuple:
    """``<face>.edge_<N>`` picks from the real ``window.selection``."""
    from kenforma.geometry.rounding_select import is_edge_identifier
    from kenforma.ui.product_vent import selected_face_identifiers

    out = []
    for ident in selected_face_identifiers(window):
        if is_edge_identifier(ident) and ident not in out:
            out.append(ident)
    return tuple(out)


def _face_of(edge: str) -> str:
    from kenforma.geometry.rounding_select import parse_edge_identifier
    parsed = parse_edge_identifier(edge)
    return str(parsed[0]) if parsed else ''


def classify_edges(part, surface: str, edges, names, unit: str = 'mm'):
    """``(kept, ignored)`` for the picked ``edges`` against ``surface``.

    ``kept`` is the edges Extend will use, in pick order. ``ignored``
    is one plain sentence per dropped pick: on another body, a second
    edge of a face already used, or an edge the kernel refuses on its
    own (shared, curved, past the face's edge count), in the kernel's
    words. Without OpenCASCADE the kernel accepts every edge on the
    body, so only the body and one-per-face rules apply.
    """
    surface = str(surface or '').strip()
    kept, ignored, faces = [], [], []
    if not surface:
        return (), ()
    for edge in edges:
        body = _body_for_ident(edge, names)
        if body != surface:
            ignored.append(
                IGNORED_OTHER_BODY.format(edge=edge, body=body,
                                          surface=surface)
                if body else IGNORED_NO_BODY.format(edge=edge))
            continue
        refusal, _checked = preflight_surface_extend_checked(
            part, SurfaceExtendSpec(surface=surface, edges=(edge,),
                                    distance=1.0, unit=unit or 'mm'))
        if refusal:
            ignored.append(refusal)
            continue
        face = _face_of(edge)
        if face in faces:
            ignored.append(IGNORED_SAME_FACE.format(edge=edge, face=face))
            continue
        faces.append(face)
        kept.append(edge)
    return tuple(kept), tuple(ignored)


def seed_extend_index(names, window) -> int:
    """Index of the body the first picked edge (else face) lies on.

    With nothing on a listed body picked, the first body.
    """
    from kenforma.ui.product_vent import selected_face_identifiers

    names = tuple(names)
    if not names:
        return -1
    picks = picked_edges(window) + selected_face_identifiers(window)
    for ident in picks:
        body = _body_for_ident(ident, names)
        if body:
            return names.index(body)
    return 0


def surface_extend_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return NEED_RUN
    if not surface_body_names(part):
        return NEED_ONE
    return ''


def surface_extend_command_enabled(window) -> bool:
    return surface_extend_disabled_reason(window) == ''


# -- validation ------------------------------------------------------------

def parse_distance(text, unit: str):
    """``(value, error)``. A finite number above zero."""
    value = parse_number(text)
    if value is None or not math.isfinite(value):
        return None, DISTANCE_INVALID.format(unit=unit_label(unit))
    if not value > 0:
        return None, DISTANCE_NONPOSITIVE.format(unit=unit_label(unit))
    return value, ''


def validate_surface_extend_input(
    *,
    surface: str = '',
    edges=(),
    distance: str = '',
    unit: str = 'mm',
    name: str = '',
    part=None,
) -> tuple:
    """``(spec, error, field)``. No OpenCASCADE.

    A duplicate name is a warning in ``error`` with a spec so OK stays
    enabled: ``Part.surface_extend`` only warns. ``field`` is empty then.
    """
    surface = str(surface or '').strip()
    if not surface:
        return None, NEED_SURFACE, FIELD_SURFACE
    edges = tuple(str(e) for e in (edges or ()) if str(e or '').strip())
    if not edges:
        return None, NEED_EDGE.format(surface=surface), FIELD_EDGES
    value, error = parse_distance(distance, unit)
    if value is None:
        return None, error, FIELD_DISTANCE
    spec = SurfaceExtendSpec(
        surface=surface, edges=edges, distance=value, unit=unit or 'mm',
        name=str(name or '').strip())
    return spec, duplicate_name_note(part, spec.name), ''


def duplicate_name_note(part, name: str) -> str:
    from kenforma.ui.product_name_warning import (
        duplicate_name_note as shared_note,
    )
    return shared_note(part, [name], noun='surface')


def plain_copy(exc) -> str:
    """Kernel message without the ``'<feature>': `` prefix or API names."""
    text = '' if exc is None else str(exc).strip()
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    for api in ('Part.surface_extend ', 'surface_extend '):
        if text.startswith(api):
            rest = text[len(api):]
            word = rest.split(' ', 1)[0]
            if word in ('edge', 'surface', 'cannot'):
                text = rest
            else:
                text = 'Extend Surface ' + rest
            break
    text = text.replace('Part.surface_extend', 'Extend Surface')
    return text[:1].upper() + text[1:]


def _occ_available() -> bool:
    try:
        import OCC.Core.BRepAlgoAPI  # noqa: F401
    except Exception:
        return False
    return True


def _distance_quantity(spec: SurfaceExtendSpec):
    from kenforma.units import Q_
    unit = spec.unit or 'mm'
    unit = 'meter' if unit == 'm' else ('inch' if unit == 'in' else unit)
    return Q_(float(spec.distance), unit)


def preflight_surface_extend_checked(part, spec) -> tuple:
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
            host.surface_extend(
                spec.surface, list(spec.edges), _distance_quantity(spec),
                name=spec.name or None)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED, True
    return '', _occ_available()


# -- source ----------------------------------------------------------------

def format_surface_extend_call(owner: str, spec: SurfaceExtendSpec,
                               source: str = '') -> str:
    unit = spec.unit or 'mm'
    edges = '[' + ', '.join(repr(e) for e in spec.edges) + ']'
    args = [repr(spec.surface), edges, _q(spec.distance, unit, source)]
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{owner}.surface_extend(' + ', '.join(args) + ')'


def apply_surface_extend(source: str, spec: SurfaceExtendSpec, *,
                         part=None, check: bool = True):
    """One extend line after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_length_unit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal, _checked = preflight_surface_extend_checked(part, spec)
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
    lines.insert(after, format_surface_extend_call(owner, spec, text))
    return SourceEdit(
        text=_join(text, lines),
        call_line=after + 1,
        summary=f'Extend surface {spec.surface}',
        base=original,
    )


def apply_surface_extend_to_window(window, spec: SurfaceExtendSpec, *,
                                   check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_surface_extend(source, spec, part=part, check=check)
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


def bind_surface_extend(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_surface_extend_dialog import (
            open_surface_extend_dialog,
        )
        open_surface_extend_dialog(window)
    return _run


def window_unit(window) -> str:
    return file_unit(window) if window is not None else 'mm'


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL', 'DISTANCE_INVALID', 'DISTANCE_NONPOSITIVE',
    'FIELD_DISTANCE', 'FIELD_EDGES', 'FIELD_NAME', 'FIELD_SURFACE',
    'KEY_SURFACE_EXTEND', 'NEED_EDGE', 'NEED_ONE', 'NEED_RUN',
    'IGNORED', 'IGNORED_NO_BODY', 'IGNORED_OTHER_BODY', 'IGNORED_SAME_FACE',
    'NEED_SURFACE', 'NO_PART', 'SURFACE_EXTEND_KEYWORDS',
    'SurfaceExtendSpec', 'TITLE_SURFACE_EXTEND', 'UNCHANGED',
    'apply_surface_extend', 'apply_surface_extend_to_window',
    'bind_surface_extend', 'classify_edges', 'duplicate_name_note',
    'format_surface_extend_call', 'parse_distance', 'picked_edges',
    'plain_copy', 'preflight_surface_extend_checked', 'seed_extend_index',
    'surface_body_names', 'surface_extend_command_enabled',
    'surface_extend_disabled_reason', 'validate_surface_extend_input',
    'window_unit',
)
