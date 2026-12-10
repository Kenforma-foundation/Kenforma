"""
kenforma.ui.product_sketch_3d
=============================
Ctrl+K 3D Sketch… — spec, validation, emit. No Qt.

Slice 1 of the 3D sketch authoring UI over the shipped public
``Part.sketch_3d`` / :class:`kenforma.sketch3d.Sketch3D` API. The form
collects a :class:`Sketch3DSpec`: a feature name, a Type (a chain of
lines, or one spline through the points) and a table of X / Y / Z
points in the document's length unit. On a line chain each line can be
locked along X, Y or Z (``sk3.parallel_to_axis``), so later edits keep
it square to the world axes. Points seed from reference points picked
in the live ``window.selection`` (pick order; their coordinates are
copied, not linked).

Plain checks run per keystroke. The kernel check builds the same
sketch on a ``copy.deepcopy`` of the last-run part with the real API,
solves it, and asks for its sweep path, so a sketch OK accepts is one
``Part.sweep(path_feature=...)`` can follow. It needs no OpenCASCADE
and takes milliseconds, so it runs live. OK writes one block after the
last statement that touches the part or one of its 3D sketches (one
undo step); a later rebuild error rolls the write back.
"""

from __future__ import annotations

import ast
import copy
import re
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_pipe_run import _q, parse_number, si_per_unit, unit_label
from kenforma.ui.product_surface_extend import _show_window_error, window_unit

KEY_SKETCH_3D = 'sketch_3d'
TITLE_SKETCH_3D = '3D Sketch\u2026'
SKETCH_3D_KEYWORDS = ('3d sketch', '3d line', '3d spline', 'space curve')
GROUP_SKETCH_3D = 'Sketch'

LINES, SPLINE = 'lines', 'spline'
KINDS = (('Lines', LINES), ('Spline', SPLINE))
AXES = ('X', 'Y', 'Z')
LOCKS = (('Free', ''), ('X', 'X'), ('Y', 'Y'), ('Z', 'Z'))
NAME_PREFIX = 'Sketch3D'
TOLERANCE_M = 1e-7

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so the part is known.'
NEED_NAME = 'Type a name for the 3D sketch.'
NAME_TAKEN = "There is already a feature called '{name}'. Type another name."
COORD_INVALID = '{axis} on point {row} must be a number in {unit}.'
TOO_FEW_LINES = 'Add at least 2 points for a line.'
TOO_FEW_SPLINE = 'A spline needs at least 3 points.'
SAME_PLACE = ('Points {prev} and {row} are in the same place. Move one of '
              'them or remove it.')
SAME_PLACE_KERNEL = ('Two points in a row are in the same place. Move one '
                     'of them or remove it.')
LOCK_OFF = ('Line {line} is locked along {axis}, but its ends differ in '
            '{others}. Make them match, or set its lock to Free.')
NOT_SOLVED = ('The locks cannot all hold at once. Free one of the lines, '
              'then try again.')
UNCHANGED = 'The 3D sketch was not added. The feature tree is unchanged.'
NO_PART = 'This file has no Part to add a 3D sketch to.'
IGNORED = 'Ignored: {pick} (only picked reference points become points).'

_KERNEL_PREFIX = re.compile(r"^(sk3\.\w+|3D sketch) '[^']*'\s*:?\s*")


@dataclass(frozen=True)
class Sketch3DSpec:
    """What OK writes. Coordinates are in ``unit``; one lock per line."""

    name: str
    kind: str
    points: tuple
    locks: tuple = ()
    unit: str = 'mm'


# -- palette -------------------------------------------------------------------

def sketch_3d_disabled_reason(window) -> str:
    if window is not None and window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    if getattr(window, '_last_part', None) is None:
        return NEED_RUN
    return ''


def sketch_3d_command_enabled(window) -> bool:
    return sketch_3d_disabled_reason(window) == ''


# -- names / seeds -------------------------------------------------------------

def taken_names(part, source: str = '') -> frozenset:
    """Feature names on the last run, plus ``name='...'`` literals of
    ``sketch_3d`` calls in ``source`` that have not run yet."""
    names = set()
    for node in getattr(part, '_features', None) or ():
        if getattr(node, 'name', None):
            names.add(str(node.name))
    try:
        tree = ast.parse(source or '')
    except SyntaxError:
        tree = None
    for node in ast.walk(tree) if tree is not None else ():
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == 'sketch_3d'):
            for kw in node.keywords:
                if (kw.arg == 'name' and isinstance(kw.value, ast.Constant)
                        and isinstance(kw.value.value, str)):
                    names.add(kw.value.value)
    return frozenset(names)


def next_name(part, source: str = '') -> str:
    """``Sketch3D<n>``: the first free one (the kernel's own prefix)."""
    taken = taken_names(part, source)
    try:
        from kenforma.part.feature_names import next_auto_name
        name = next_auto_name(part, 'sketch_3d', *taken)
    except Exception:
        name = ''
    n = 1
    while not name or name in taken:
        name, n = f'{NAME_PREFIX}{n}', n + 1
    return name


def _shown(value: float) -> str:
    text = f'{float(value):.6g}'
    return '0' if text == '-0' else text


def picked_reference_points(window) -> tuple:
    """``(points, ignored)``: picked reference points in pick order as
    ``(name, xyz_si)``, and every other pick."""
    from kenforma.ui.product_vent import selected_face_identifiers

    part = getattr(window, '_last_part', None)
    by_name = {str(getattr(p, 'name', '')): p
               for p in (getattr(part, 'reference_points', None) or ())}
    points, ignored = [], []
    for ident in selected_face_identifiers(window):
        ref = by_name.get(ident)
        if ref is not None and ident not in [n for n, _ in points]:
            points.append((ident, tuple(float(v) for v in ref.point[:3])))
        elif ref is None:
            ignored.append(ident)
    return tuple(points), tuple(ignored)


def seed_rows(window, unit: str) -> tuple:
    """``(rows, locks, ignored)`` as text. Two or more picked reference
    points are the rows (all Free); one picked point is followed by a
    point 20 mm along X (locked X); none gives 0,0,0 → 20,0,0 → 20,0,20
    mm locked X then Z."""
    per = si_per_unit(unit or 'mm')
    picked, ignored = picked_reference_points(window)

    def row(xyz_si):
        return tuple(_shown(v / per) for v in xyz_si)

    if len(picked) >= 2:
        rows = tuple(row(xyz) for _n, xyz in picked)
        return rows, ('',) * (len(rows) - 1), ignored
    if len(picked) == 1:
        x, y, z = picked[0][1]
        return (row((x, y, z)), row((x + 0.02, y, z))), ('X',), ignored
    return ((row((0, 0, 0)), row((0.02, 0, 0)), row((0.02, 0, 0.02))),
            ('X', 'Z'), ignored)


# -- validation ----------------------------------------------------------------

def validate_sketch_3d(name: str, kind: str, rows, locks=(), unit: str = 'mm',
                       taken=frozenset()) -> tuple:
    """``(spec, error)`` with no kernel call. ``rows`` are X/Y/Z texts."""
    name = str(name or '').strip()
    if not name:
        return None, NEED_NAME
    if name in taken:
        return None, NAME_TAKEN.format(name=name)
    kind = SPLINE if kind == SPLINE else LINES
    label, per, points = unit_label(unit), si_per_unit(unit or 'mm'), []
    for i, texts in enumerate(rows, start=1):
        xyz = []
        for axis, text in zip(AXES, texts):
            value = parse_number(text)
            if value is None:
                return None, COORD_INVALID.format(axis=axis, row=i, unit=label)
            xyz.append(value)
        points.append(tuple(xyz))
    if kind == LINES and len(points) < 2:
        return None, TOO_FEW_LINES
    if kind == SPLINE and len(points) < 3:
        return None, TOO_FEW_SPLINE
    for i in range(1, len(points)):
        gap = max(abs(a - b) for a, b in zip(points[i - 1], points[i])) * per
        if gap < TOLERANCE_M:
            return None, SAME_PLACE.format(prev=i, row=i + 1)
    out_locks = ()
    if kind == LINES:
        locks = tuple(locks or ())
        out_locks = tuple(
            (locks[i] if i < len(locks) and locks[i] in AXES else '')
            for i in range(len(points) - 1))
        for i, axis in enumerate(out_locks):
            if not axis:
                continue
            a, b = points[i], points[i + 1]
            off = [ax for k, ax in enumerate(AXES)
                   if ax != axis and abs(a[k] - b[k]) * per >= TOLERANCE_M]
            if off:
                return None, LOCK_OFF.format(
                    line=i + 1, axis=axis, others=' and '.join(off))
    return Sketch3DSpec(name, kind, tuple(points), out_locks, unit or 'mm'), ''


def plain_copy(exc) -> str:
    """Kernel text in plain words: no ``sk3.`` prefix, no API name."""
    text = '' if exc is None else str(exc).strip()
    if 'has not converged' in text or 'OVERCONSTRAINED' in text:
        return NOT_SOLVED
    if 'coincident consecutive' in text or 'zero-length' in text:
        return SAME_PLACE_KERNEL
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    text = text.replace('sk3.', '').replace('Part.sketch_3d', 'the 3D sketch')
    return text[:1].upper() + text[1:]


def _quantity_unit(unit: str):
    from kenforma.units import Q_
    name = {'m': 'meter', 'in': 'inch', 'um': 'micrometer'}.get(unit, unit or 'mm')
    return lambda v: Q_(float(v), name)


def build_on(part, spec: Sketch3DSpec):
    """The real API calls OK's block makes, on ``part``. Returns the
    :class:`Sketch3D`."""
    q = _quantity_unit(spec.unit)
    sk3 = part.sketch_3d(name=spec.name)
    xyz = [tuple(q(v) for v in p) for p in spec.points]
    if spec.kind == SPLINE:
        sk3.spline(xyz)
        return sk3
    points = [sk3.point(p) for p in xyz]
    lines = [sk3.line(a, b) for a, b in zip(points, points[1:])]
    locks = [sk3.parallel_to_axis(lines[i], axis)
             for i, axis in enumerate(spec.locks) if axis]
    if locks:
        sk3.constrain(*locks)
    return sk3


def preflight_sketch_3d(part, spec) -> str:
    """'' when the copy accepts the calls, solves, and gives a sweep path."""
    if spec is None:
        return UNCHANGED
    if part is None:
        return NEED_RUN
    host = copy.deepcopy(part)
    try:
        sk3 = build_on(host, spec)
        sk3.path_points_si()
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED
    return ''


# -- emit ----------------------------------------------------------------------

def variable_for(name: str, source: str = '') -> str:
    """A fresh Python name for the sketch: ``Sketch3D1`` → ``sketch3d1``."""
    base = re.sub(r'\W+', '_', str(name or '').strip().lower()).strip('_')
    if not base or base[0].isdigit():
        base = 'sketch3d_' + base if base else 'sketch3d'
    try:
        used = {n.id for n in ast.walk(ast.parse(source or ''))
                if isinstance(n, ast.Name)}
    except SyntaxError:
        used = set()
    import keyword
    out, n = base, 2
    while (out in used or keyword.iskeyword(out)
           or any(f'{out}_{s}' in used for s in ('points', 'lines'))):
        out, n = f'{base}_{n}', n + 1
    return out


def format_sketch_3d_block(owner: str, spec: Sketch3DSpec, source: str = '',
                           var: str = '') -> list:
    """The source lines OK writes, in order."""
    unit = spec.unit or 'mm'
    var = var or variable_for(spec.name, source)
    rows = ['    (' + ', '.join(_q(v, unit, source) for v in p) + '),'
            for p in spec.points]
    head = f'{var} = {owner}.sketch_3d(name={spec.name!r})'
    if spec.kind == SPLINE:
        return [head, f'{var}.spline(['] + rows + ['])']
    out = [head, f'{var}_points = [{var}.point(xyz) for xyz in ['] + rows + [
        ']]',
        f'{var}_lines = [{var}.line(a, b)',
        f'{" " * (len(var) + 10)}for a, b in zip({var}_points, '
        f'{var}_points[1:])]']
    locks = [f"    {var}.parallel_to_axis({var}_lines[{i}], {axis!r}),"
             for i, axis in enumerate(spec.locks) if axis]
    if locks:
        out += [f'{var}.constrain('] + locks + [')']
    return out


def _sketch_vars(tree, owner: str) -> set:
    names = set()
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == 'sketch_3d'
                and isinstance(node.value.func.value, ast.Name)
                and node.value.func.value.id == owner):
            names.add(node.targets[0].id)
    return names


def insert_after(tree, owner: str) -> int:
    """1-based end line of the last top-level statement that touches the
    part or a 3D sketch it made, so one sketch block is never split."""
    from kenforma.ui.hole_emit import _last_part_line
    last = _last_part_line(tree, owner)
    if last <= 0:
        return last
    sketches = _sketch_vars(tree, owner)
    for node in tree.body:
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        prefixed = {n for n in names
                    for v in sketches if n.startswith(v + '_')}
        if names & sketches or prefixed:
            last = max(last, node.end_lineno or node.lineno)
    return last


def apply_sketch_3d(source: str, spec, *, part=None, check: bool = True):
    """One block after the part's last statement, or a refusal."""
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_length_unit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal = preflight_sketch_3d(part, spec)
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
    after = insert_after(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)
    lines = text.splitlines()
    block = format_sketch_3d_block(owner, spec, text)
    lines[after:after] = block
    return SourceEdit(text=_join(text, lines), call_line=after + 1,
                      summary=f'3D sketch {spec.name}', base=source)


def apply_sketch_3d_to_window(window, spec, *, check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = apply_sketch_3d(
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


def bind_sketch_3d(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_sketch_3d_dialog import open_sketch_3d_dialog
        open_sketch_3d_dialog(window)
    return _run


__all__ = (
    'ASSEMBLY_REFUSAL', 'AXES', 'COORD_INVALID', 'GROUP_SKETCH_3D',
    'IGNORED', 'KEY_SKETCH_3D', 'KINDS', 'LINES', 'LOCKS', 'LOCK_OFF',
    'NAME_TAKEN', 'NEED_NAME', 'NEED_RUN', 'NOT_SOLVED', 'NO_PART',
    'SAME_PLACE', 'SAME_PLACE_KERNEL', 'SKETCH_3D_KEYWORDS', 'SPLINE', 'Sketch3DSpec',
    'TITLE_SKETCH_3D', 'TOO_FEW_LINES', 'TOO_FEW_SPLINE', 'UNCHANGED',
    'apply_sketch_3d', 'apply_sketch_3d_to_window', 'bind_sketch_3d',
    'build_on', 'format_sketch_3d_block', 'insert_after', 'next_name',
    'picked_reference_points', 'plain_copy', 'preflight_sketch_3d',
    'seed_rows', 'sketch_3d_command_enabled', 'sketch_3d_disabled_reason',
    'taken_names', 'validate_sketch_3d', 'variable_for', 'window_unit',
)
