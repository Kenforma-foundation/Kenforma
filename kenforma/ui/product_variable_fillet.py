"""
kenforma.ui.product_variable_fillet
===================================
Ctrl+K Variable Size Fillet… — spec, validation, emit.

No Qt. The dialog collects a :class:`VariableFilletSpec`: one edge
picked in the viewport (``<face>.edge_<N>`` from the real
``window.selection``) and a table of ``(position, radius)`` stations,
radius in the document's length unit. Plain checks run per keystroke.
The kernel check runs the real ``Part.fillet_variable`` on a copy of
the last-run part and then builds that copy (about 1.6 s on a 20 mm
cube), so the dialog only runs it debounced or on OK. OK writes one
``part.fillet_variable`` line through the editor undo path; a later
rebuild error rolls the write back.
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
from kenforma.ui.product_pipe_run import _q, parse_number, si_per_unit, unit_label
from kenforma.ui.product_surface_extend import (
    _show_window_error,
    picked_edges,
    window_unit,
)

KEY_VARIABLE_FILLET = 'variable_fillet'
TITLE_VARIABLE_FILLET = 'Variable Size Fillet\u2026'
VARIABLE_FILLET_KEYWORDS = ('variable fillet', 'variable radius', 'radius law')

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so its edges are known.'
NEED_EDGE = ('Select one edge in the viewport, then reopen '
             'Variable Size Fillet.')
IGNORED = 'Ignored: {pick} (only the first picked edge is used).'
TOO_FEW = 'Add at least 2 stations.'
POSITION_INVALID = 'Position on row {row} must be a number from 0 to 1.'
NOT_INCREASING = ('Positions must increase down the table: row {row} is '
                  'not more than row {prev}.')
ENDS = 'The first position must be 0 and the last must be 1.'
RADIUS_INVALID = 'Radius on row {row} must be a number in {unit}.'
RADIUS_NONPOSITIVE = 'Radius on row {row} must be more than 0 {unit}.'
TOO_LARGE = ('A radius is too large for this part. Make the largest '
             'radius smaller.')
CLOSED = ('This edge is a closed loop, so a start-to-end radius change '
          'has no start. Pick an open edge.')
TANGENT = ('This edge runs smoothly into the next edge, so the radius '
           'change would spread onto it. Pick an edge with sharp corners '
           'at both ends.')
UNCHANGED = 'The fillet was not added. The feature tree is unchanged.'
NO_PART = 'This file has no Part to add a fillet to.'

_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")
_METHOD = 'Part.fillet_variable '


@dataclass(frozen=True)
class VariableFilletSpec:
    """What OK writes. Radii are in ``unit``; positions run 0..1."""

    edge: str
    stations: tuple
    unit: str = 'mm'


def seed_edge(window) -> tuple:
    """``(edge, ignored)``: the first edge in the live selection."""
    from kenforma.ui.product_vent import selected_face_identifiers

    edges = picked_edges(window)
    edge = edges[0] if edges else ''
    ignored = tuple(p for p in selected_face_identifiers(window) if p != edge)
    return edge, ignored


def seed_rows(unit: str) -> tuple:
    """0 / 0.5 / 1 at 2, 4, 2 mm, shown in the document unit."""
    per = si_per_unit(unit or 'mm')
    return tuple((u, f'{mm * 0.001 / per:g}')
                 for u, mm in (('0', 2), ('0.5', 4), ('1', 2)))


def variable_fillet_disabled_reason(window) -> str:
    if window is not None and window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    if getattr(window, '_last_part', None) is None:
        return NEED_RUN
    return ''


def variable_fillet_command_enabled(window) -> bool:
    return variable_fillet_disabled_reason(window) == ''


def validate_variable_fillet(edge: str, rows, unit: str = 'mm') -> tuple:
    """``(spec, error)`` with no kernel call. ``rows`` are text pairs."""
    if not str(edge or '').strip():
        return None, NEED_EDGE
    rows = tuple(rows)
    if len(rows) < 2:
        return None, TOO_FEW
    label, out, prev = unit_label(unit), [], None
    for i, (u_text, r_text) in enumerate(rows, start=1):
        u = parse_number(u_text)
        if u is None or not 0.0 <= u <= 1.0:
            return None, POSITION_INVALID.format(row=i)
        if prev is not None and u <= prev:
            return None, NOT_INCREASING.format(row=i, prev=i - 1)
        prev = u
        r = parse_number(r_text)
        if r is None:
            return None, RADIUS_INVALID.format(row=i, unit=label)
        if not r > 0:
            return None, RADIUS_NONPOSITIVE.format(row=i, unit=label)
        out.append((u, r))
    if out[0][0] != 0.0 or out[-1][0] != 1.0:
        return None, ENDS
    return VariableFilletSpec(str(edge).strip(), tuple(out), unit or 'mm'), ''


def plain_copy(exc) -> str:
    """Kernel text in plain words: no feature prefix, no API name."""
    from kenforma.part import _fillet_variable as K
    text = '' if exc is None else str(exc).strip()
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    for kernel, plain in ((K.RADIUS_TOO_LARGE, TOO_LARGE),
                          (K.CLOSED_EDGE, CLOSED), (K.TANGENT_CHAIN, TANGENT)):
        if kernel in text:
            return plain
    text = text.replace(_METHOD, '').replace('Part.fillet_variable', 'the fillet')
    return text[:1].upper() + text[1:]


def _radii(spec: VariableFilletSpec) -> list:
    from kenforma.units import Q_
    unit = {'m': 'meter', 'in': 'inch'}.get(spec.unit, spec.unit or 'mm')
    return [(float(u), Q_(float(r), unit)) for u, r in spec.stations]


def preflight_variable_fillet(part, spec) -> str:
    """'' when the call is accepted and (with OpenCASCADE) the copy builds."""
    if spec is None:
        return UNCHANGED
    if part is None:
        return NEED_RUN
    host = copy.deepcopy(part)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            host.fillet_variable(spec.edge, radii=_radii(spec))
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED
    try:
        from kenforma.export.step import (
            ExportUnavailableError, FeatureBuildError, FeatureEvaluator,
        )
    except ImportError:
        return ''
    try:
        FeatureEvaluator(host, posed=False).evaluate(use_cache=True)
    except ExportUnavailableError:
        return ''
    except FeatureBuildError as exc:
        return plain_copy(exc) or UNCHANGED
    return ''


def format_variable_fillet_call(owner: str, spec: VariableFilletSpec,
                                source: str = '') -> str:
    unit = spec.unit or 'mm'
    radii = ', '.join(f'({float(u)!r}, {_q(r, unit, source)})'
                      for u, r in spec.stations)
    return f'{owner}.fillet_variable({spec.edge!r}, radii=[{radii}])'


def apply_variable_fillet(source: str, spec, *, part=None, check: bool = True):
    """One fillet line after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_length_unit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal = preflight_variable_fillet(part, spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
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
    lines.insert(after, format_variable_fillet_call(owner, spec, text))
    return SourceEdit(text=_join(text, lines), call_line=after + 1,
                      summary=f'Variable fillet {spec.edge}', base=source)


def apply_variable_fillet_to_window(window, spec, *, check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = apply_variable_fillet(
        source, spec, part=getattr(window, '_last_part', None), check=check)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn) or not replace_fn(edit.text, label=edit.summary):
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
        refused = Refusal(plain_copy(outcome.message) or UNCHANGED, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_variable_fillet(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_variable_fillet_dialog import (
            open_variable_fillet_dialog,
        )
        open_variable_fillet_dialog(window)
    return _run

