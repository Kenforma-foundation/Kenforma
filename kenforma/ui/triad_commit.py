"""
kenforma.ui.triad_commit
========================
Assembly placement edits for one Move session.

No Qt. No sketch rewrite. A part solid is refused. Mate calls are
left alone. The caller writes the returned spans with
``replace_spans``.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from kenforma.assembly import PartInstance
from kenforma.ui.dimension_drag import format_magnitude

PART_REFUSAL = (
    "Move works on assembly components. Moving a part body isn't "
    "supported yet. Nothing was moved."
)

SELECT_COMPONENT = 'Select a component first, then choose Move.'

MOVE_START = (
    'Move. Drag a handle or type a number. Enter commits. Esc cancels.'
)

MOVE_CANCELLED = 'Move cancelled.'

NO_PART_ASSIGN = (
    'No Part() assignment to place set_pose after. Nothing was moved.'
)
BODY_MOVED = 'Moved.'
SKETCH_SITTING_REFUSAL = (
    'Exit Sketch first, then choose Move. Nothing was moved.'
)
ROLLBACK_REFUSAL = (
    'Clear the rollback bar first, then choose Move. Nothing was moved.'
)

_PLACEMENT = ('translate', 'rotate_x', 'rotate_y', 'rotate_z', 'set_pose')
_BODY_PLACEMENT = ('set_pose',)
_ROTATE = ('rotate_x', 'rotate_y', 'rotate_z')
_COMPOUND_KIND = {
    ast.FunctionDef: 'a function',
    ast.AsyncFunctionDef: 'a function',
    ast.ClassDef: 'a class',
    ast.If: 'an if block',
    ast.For: 'a for loop',
    ast.AsyncFor: 'a for loop',
    ast.While: 'a while loop',
    ast.With: 'a with block',
    ast.AsyncWith: 'a with block',
    ast.Try: 'a try block',
    ast.Match: 'a match block',
}
if hasattr(ast, 'TryStar'):
    _COMPOUND_KIND[ast.TryStar] = 'a try block'


@dataclass(frozen=True)
class TriadCommit:
    """Spans to write, the pose a re-run must match, and any refusal."""

    edits: tuple
    preview: np.ndarray | None
    refusal: str | None = None
    warning: str | None = None


def part_move_refusal() -> str:
    """Ctrl+K Move on a part solid. The file is not written."""
    return PART_REFUSAL


def mate_pull_warning(assembly, name: str, *,
                      translate_mm=(0.0, 0.0, 0.0),
                      rotate_deg: float | None = None,
                      rotate_axis: str | None = None,
                      pivot=None,
                      rotation=None) -> str | None:
    """Warn when the pending motion is outside :class:`InstanceDof`.

    The classifier reads that query and nothing else about mates.
    A translation ``d`` is the twist ``(d, 0)``. A rotation about
    axis ``a`` through centre ``c``, with the part at origin ``o``,
    is ``(a × (o - c), a)``: the velocity of the origin under the
    Jacobian's ``Rot(w) @ R``, ``t + v``. A ring at the instance
    origin is ``(0, a)``. Each of those twists, including the axis of
    a composed ``rotation``, is projected onto ``free_twists``. The
    motion is free when every residual is within tolerance. No
    assembly means no warning. A grounded instance (``n_free == 0``)
    warns even before a drag. The placement is still written.
    """
    if assembly is None or not name:
        return None
    instance = _instance_named(assembly, name)
    if instance is None:
        return None
    from kenforma.assembly.dof import instance_dof
    dof = instance_dof(assembly, instance)
    if _motion_is_free(
            dof, translate_mm, rotate_deg=rotate_deg,
            rotate_axis=rotate_axis, origin=_origin_m(instance),
            pivot=pivot, rotation=rotation):
        return None
    return f'Mates on {name} will pull it back on the next solve.'


def _instance_named(assembly, name: str):
    for instance in getattr(assembly, 'instances', ()) or ():
        if getattr(instance, 'name', None) == name:
            return instance
    return None


def _origin_m(instance) -> np.ndarray:
    transform = getattr(instance, 'transform', None)
    if transform is None:
        return np.zeros(3, dtype=float)
    return np.asarray(transform, dtype=float).reshape(4, 4)[:3, 3].copy()


def _spin_twist(axis, centre, origin) -> np.ndarray:
    """``(v, w) = (a × (o - c), a)`` for a unit spin about ``centre``.

    ``o`` is the part origin and ``c`` is the centre the ring turns
    about. ``v`` is the origin's velocity when ``R' = Rot(w) @ R`` and
    ``t' = t + v``. A ring at the instance origin has ``c = o``, so
    the twist is ``(0, a)``.
    """
    direction = np.asarray(axis, dtype=float).reshape(3)
    length = float(np.linalg.norm(direction))
    twist = np.zeros(6, dtype=float)
    if length <= 1e-15:
        return twist
    direction = direction / length
    origin_v = np.asarray(origin, dtype=float).reshape(3)
    centre_v = (
        origin_v if centre is None
        else np.asarray(centre, dtype=float).reshape(3))
    twist[:3] = np.cross(direction, origin_v - centre_v)
    twist[3:] = direction
    return twist


def _matrix_axis(rotation):
    """Unit axis of a composed ring rotation, or None when it is idle."""
    if rotation is None:
        return None
    matrix = np.asarray(rotation, dtype=float)
    if matrix.shape != (3, 3):
        return None
    from scipy.spatial.transform import Rotation
    rotvec = Rotation.from_matrix(matrix).as_rotvec()
    length = float(np.linalg.norm(rotvec))
    if length <= 1e-12:
        return None
    return rotvec / length


def _motion_is_free(dof, translate_mm, *, rotate_deg, rotate_axis,
                    origin, pivot, rotation=None) -> bool:
    translation = np.asarray(translate_mm, dtype=float).reshape(3)
    sliding = float(np.linalg.norm(translation)) > 1e-9
    spinning = (
        rotate_axis in _AXIS_VECTOR
        and rotate_deg is not None
        and abs(float(rotate_deg)) > 1e-12
    )
    composed = _matrix_axis(rotation)
    if not sliding and not spinning and composed is None:
        return dof.n_free != 0
    basis = tuple(getattr(dof, 'free_twists', ()) or ())
    if sliding and not _twist_in_span(
            np.concatenate((translation / 1000.0, (0.0, 0.0, 0.0))), basis):
        return False
    if spinning and not _twist_in_span(
            _spin_twist(_AXIS_VECTOR[rotate_axis], pivot, origin), basis):
        return False
    if composed is not None and not _twist_in_span(
            _spin_twist(composed, pivot, origin), basis):
        return False
    return True


def _twist_in_span(twist, basis) -> bool:
    scale = float(np.linalg.norm(twist))
    if scale <= 1e-15:
        return True
    if not basis:
        return False
    columns = np.stack(
        [np.asarray(column, dtype=float).reshape(6) for column in basis],
        axis=1)
    coefficients, *_ = np.linalg.lstsq(columns, twist, rcond=None)
    leftover = twist - columns @ coefficients
    return float(np.linalg.norm(leftover)) <= 1e-6 * scale


_AXIS_VECTOR = {
    'x': (1.0, 0.0, 0.0),
    'y': (0.0, 1.0, 0.0),
    'z': (0.0, 0.0, 1.0),
}


def commit_move(source: str, name: str, *,
                translate_mm=(0.0, 0.0, 0.0),
                rotate_deg: float | None = None,
                rotate_axis: str | None = None,
                assembly=None,
                rotation=None,
                pivot=None) -> TriadCommit:
    """One pending pose as span edits against ``source``.

    ``translate_mm`` is a world delta. ``rotate_deg`` is about
    ``rotate_axis`` (``x``, ``y``, or ``z``) when the session rotated.
    Both together, or a rotation that is not the last same-axis
    ``rotate_*``, become one ``set_pose``. ``rotation`` is a 3×3
    world delta used when two ring axes were dragged; that also
    becomes one ``set_pose``, one span per placement statement.
    """
    warning = mate_pull_warning(
        assembly, name,
        translate_mm=translate_mm,
        rotate_deg=rotate_deg,
        rotate_axis=rotate_axis,
        pivot=pivot,
        rotation=rotation)
    try:
        return _commit_move(
            source, name, translate_mm, rotate_deg, rotate_axis,
            warning, rotation)
    except (ValueError, AttributeError):
        return TriadCommit(
            (), None,
            refusal='That argument is an expression. Nothing was moved.',
            warning=warning)


def _commit_move(source, name, translate_mm, rotate_deg, rotate_axis,
                 warning, rotation) -> TriadCommit:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return TriadCommit(
            (), None,
            refusal=f'Source does not parse on line {exc.lineno}. '
                    f'Nothing was moved.',
            warning=warning)
    found = _find_chain(tree, name)
    if isinstance(found, str):
        return TriadCommit((), None, refusal=found, warning=warning)
    assign, calls = found
    translated = any(abs(float(v)) > 1e-12 for v in translate_mm)
    rotated = rotate_deg is not None and abs(float(rotate_deg)) > 1e-12
    composed = rotation is not None
    if not translated and not rotated and not composed:
        preview = _matrix_of(calls)
        return TriadCommit((), preview, warning=warning)
    refusal = _refuse_calls(source, calls, translate_mm, rotate_axis)
    if refusal:
        return TriadCommit((), None, refusal=refusal, warning=warning)

    if composed or (
            rotated and (translated or not _last_same_axis(calls, rotate_axis))):
        return _commit_set_pose(
            source, name, assign, calls, translate_mm,
            rotate_deg if rotated else 0.0,
            rotate_axis if rotated else None,
            warning, rotation=rotation)
    if rotated:
        return _commit_rotate(source, calls, rotate_axis, float(rotate_deg),
                              warning)
    if _translate_call(calls) is not None:
        return _commit_translate(source, calls, translate_mm, warning)
    return _append_translate(source, name, assign, calls, translate_mm, warning)


def commit_body_move(source: str, name: str, *,
                     translate_mm=(0.0, 0.0, 0.0),
                     rotate_deg: float | None = None,
                     rotate_axis: str | None = None,
                     rotation=None) -> TriadCommit:
    """Write ``part.set_pose`` for a body-Move session.

    Insert after the last modelling statement and before the first
    later read/export. Collapse every module-scope ``set_pose`` into
    one six-argument call. Units import is a second span in the same
    batch.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return TriadCommit(
            (), None,
            refusal=f'Source does not parse on line {exc.lineno}. '
                    f'Nothing was moved.')
    found = _find_part_assign(tree, name)
    if isinstance(found, str):
        return TriadCommit((), None, refusal=found)
    assign = found
    name = assign.targets[0].id
    nested = _nested_placement(tree, name, attrs=_BODY_PLACEMENT)
    if nested is not None:
        return TriadCommit((), None, refusal=nested)
    calls = _collect_body_poses(tree, name)
    refusal = _refuse_body_calls(source, calls)
    if refusal:
        return TriadCommit((), None, refusal=refusal)
    try:
        current = _matrix_of(calls)
    except (ValueError, AttributeError, IndexError):
        return TriadCommit(
            (), None,
            refusal='That argument is an expression. Nothing was moved.')
    preview = _apply_pending(
        current, translate_mm,
        rotate_deg if rotate_deg is not None else 0.0,
        rotate_axis, rotation=rotation)
    tx, ty, tz, rx, ry, rz = _pose_arguments(preview)
    text = (
        f'{name}.set_pose({tx} * mm, {ty} * mm, {tz} * mm, '
        f'{rx} * degree, {ry} * degree, {rz} * degree)'
    )
    if calls:
        edits = []
        for index, (stmt, _call) in enumerate(calls):
            start = _stmt_start(source, stmt)
            end = _stmt_end(source, stmt)
            replacement = text + '\n' if index == 0 else ''
            edits.append((start, end, source[start:end], replacement))
        pose_edits = tuple(edits)
    else:
        anchor = _body_insert_anchor(tree, name, assign)
        if isinstance(anchor, str):
            return TriadCommit((), None, refusal=anchor)
        kind, stmt = anchor
        if kind == 'before':
            start = _stmt_start(source, stmt)
            pose_edits = ((start, start, '', text + '\n'),)
        else:
            end = _stmt_end(source, stmt)
            pose_edits = ((end, end, '', text + '\n'),)
    import_edits = _ensure_mm_degree_spans(source, tree)
    written = _set_pose_matrix(tx, ty, tz, rx, ry, rz)
    return TriadCommit(import_edits + pose_edits, written)


def _find_part_assign(tree, name: str):
    """The sole top-level ``Part()`` assign, or the one named ``name``.

    A body session carries no name (spec: one top-level ``Part()``
    assign). An explicit name still matches that variable.
    """
    assignments = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and _is_part_call(node.value)
        and (not name or node.targets[0].id == name)
    ]
    if len(assignments) > 1:
        label = name or assignments[0].targets[0].id
        lines = ' and '.join(f'line {node.lineno}' for node in assignments)
        return f'{label} is assigned on {lines}. Nothing was moved.'
    if not assignments:
        return NO_PART_ASSIGN
    return assignments[0]


def _is_part_call(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == 'Part'
    if isinstance(func, ast.Attribute):
        return func.attr == 'Part'
    return False


def _collect_body_poses(tree, name: str):
    calls = []
    for node in tree.body:
        call = _placement_call(node, name)
        if call is not None and call.func.attr == 'set_pose':
            calls.append((node, call))
    return calls


def _body_insert_anchor(tree, name: str, assign):
    last_modelling = assign
    first_read_after = None
    seen_assign = False
    for node in tree.body:
        if node is assign:
            seen_assign = True
            continue
        if not seen_assign:
            continue
        if _is_modelling_stmt(node, name):
            last_modelling = node
            first_read_after = None
            continue
        if _names_part(node, name):
            if first_read_after is None:
                first_read_after = node
    if first_read_after is not None:
        return 'before', first_read_after
    return 'after', last_modelling


def _is_modelling_stmt(node, name: str) -> bool:
    from kenforma.part import _PUBLIC_PART_METHODS
    modelling = set(_PUBLIC_PART_METHODS) | {'offset_plane', 'sketch'}
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for dec in node.decorator_list:
            if _is_method_call(dec, name, {'sketch'}):
                return True
        return False
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return _is_method_call(node.value, name, modelling)
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return _is_method_call(node.value, name, modelling)
    return False


def _is_method_call(node, name: str, methods) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if not isinstance(func.value, ast.Name) or func.value.id != name:
        return False
    return func.attr in methods


def _names_part(node, name: str) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id == name:
            return True
    return False


def _ensure_mm_degree_spans(source: str, tree) -> tuple:
    """Spans that add ``mm`` / ``degree`` to a units import, or insert one."""
    imported = set()
    units_import = None
    for node in tree.body:
        if not (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma.units'
                and (node.level or 0) == 0):
            continue
        units_import = node
        for alias in node.names:
            imported.add(alias.name)
    missing = [name for name in ('mm', 'degree') if name not in imported]
    if not missing:
        return ()
    if units_import is not None and (
            units_import.end_lineno or units_import.lineno
            ) == units_import.lineno:
        start = _stmt_start(source, units_import)
        end = _stmt_end(source, units_import)
        line = source[start:end]
        stripped = line.rstrip('\n')
        newline = line[len(stripped):]
        text = stripped + ', ' + ', '.join(missing) + newline
        if not text.endswith('\n') and line.endswith('\n'):
            text += '\n'
        return ((start, end, source[start:end], text),)
    after = None
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            after = node
    insert = 'from kenforma.units import mm, degree\n'
    if after is None:
        return ((0, 0, '', insert),)
    end = _stmt_end(source, after)
    return ((end, end, '', insert),)


def _find_chain(tree, name: str):
    assignments = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == name
    ]
    if len(assignments) > 1:
        lines = ' and '.join(f'line {node.lineno}' for node in assignments)
        return (f'{name} is assigned on {lines}. Nothing was moved.')
    nested = _nested_placement(tree, name)
    if nested is not None:
        return nested
    if not assignments:
        return (f'{name} has no insert() assignment. Nothing was moved.')
    assign = assignments[0]
    calls = []
    seen = False
    for node in tree.body:
        if node is assign:
            seen = True
            continue
        if not seen:
            continue
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == name
                for target in node.targets):
            break
        call = _placement_call(node, name)
        if call is not None:
            calls.append((node, call))
    return assign, calls


def _nested_placement(tree, name: str, *, attrs=_PLACEMENT) -> str | None:
    for node in tree.body:
        kind = _COMPOUND_KIND.get(type(node))
        if kind is None:
            continue
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Attribute):
                continue
            if not isinstance(sub.value, ast.Name) or sub.value.id != name:
                continue
            if sub.attr not in attrs:
                continue
            return (
                f'Placement of {name} is inside {kind} on '
                f'line {sub.lineno}. Nothing was moved.'
            )
    return None


def _placement_call(stmt, name: str):
    if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
        return None
    func = stmt.value.func
    if not isinstance(func, ast.Attribute):
        return None
    if not isinstance(func.value, ast.Name) or func.value.id != name:
        return None
    if func.attr not in _PLACEMENT:
        return None
    return stmt.value


def _last_same_axis(calls, axis: str | None) -> bool:
    if axis not in ('x', 'y', 'z'):
        return False
    rotates = [call for _stmt, call in calls if call.func.attr in _ROTATE]
    if not rotates:
        return False
    return rotates[-1].func.attr == f'rotate_{axis}'


def _commit_translate(source, calls, translate_mm, warning) -> TriadCommit:
    target = _translate_call(calls)
    _stmt, call = target
    edits = []
    for index, delta in enumerate(translate_mm):
        if abs(float(delta)) <= 1e-12:
            continue
        arg = call.args[index] if index < len(call.args) else None
        if arg is None:
            return TriadCommit(
                (), None,
                refusal='That argument is an expression. Nothing was moved.',
                warning=warning)
        edit = _add_length(source, arg, float(delta))
        if isinstance(edit, str):
            return TriadCommit((), None, refusal=edit, warning=warning)
        edits.append(edit)
    if not edits:
        return TriadCommit((), _matrix_of(calls), warning=warning)
    preview = _matrix_of(calls, translate_mm=translate_mm, edit=call)
    return TriadCommit(tuple(edits), preview, warning=warning)


def _translate_call(calls):
    found = None
    for stmt, call in calls:
        if call.func.attr == 'translate':
            found = (stmt, call)
        elif call.func.attr == 'set_pose':
            found = (stmt, call)
    return found


def _append_translate(source, name, assign, calls, translate_mm, warning):
    tx, ty, tz = (format_magnitude(float(v)) for v in translate_mm)
    text = f'{name}.translate({tx} * mm, {ty} * mm, {tz} * mm)\n'
    anchor = calls[-1][0] if calls else assign
    if anchor is None:
        return TriadCommit(
            (), None,
            refusal=f'{name} has no insert() to place translate after. '
                    f'Nothing was moved.',
            warning=warning)
    end = _stmt_end(source, anchor)
    from kenforma.units import mm
    inst_matrix = _matrix_of(calls)
    inst = PartInstance('preview', Path('.'), None, None)
    inst.transform = inst_matrix
    inst.translate(float(tx) * mm, float(ty) * mm, float(tz) * mm)
    preview = np.array(inst.transform, dtype=np.float64, copy=True)
    return TriadCommit(((end, end, '', text),), preview, warning=warning)


def _commit_rotate(source, calls, axis, degrees, warning) -> TriadCommit:
    call = None
    for _stmt, candidate in calls:
        if candidate.func.attr == f'rotate_{axis}':
            call = candidate
    if call is None or not call.args:
        return TriadCommit(
            (), None,
            refusal=f'No rotate_{axis} literal to edit. Nothing was moved.',
            warning=warning)
    edit = _add_angle(source, call.args[0], degrees)
    if isinstance(edit, str):
        return TriadCommit((), None, refusal=edit, warning=warning)
    preview = _matrix_of(
        calls, rotate_axis=axis, rotate_deg=degrees, edit=call)
    return TriadCommit((edit,), preview, warning=warning)


def _commit_set_pose(source, name, assign, calls, translate_mm, rotate_deg,
                     rotate_axis, warning, have_assign=True,
                     rotation=None) -> TriadCommit:
    current = _matrix_of(calls)
    preview = _apply_pending(
        current, translate_mm, rotate_deg, rotate_axis, rotation=rotation)
    tx, ty, tz, rx, ry, rz = _pose_arguments(preview)
    text = (
        f'{name}.set_pose({tx} * mm, {ty} * mm, {tz} * mm, '
        f'{rx} * degree, {ry} * degree, {rz} * degree)'
    )
    if calls:
        # One span per placement statement. The range from the first
        # call to the last would delete an insert, a mate, or a
        # comment that sits between them.
        edits = []
        for index, (stmt, _call) in enumerate(calls):
            start = _stmt_start(source, stmt)
            end = _stmt_end(source, stmt)
            replacement = text + '\n' if index == 0 else ''
            edits.append((start, end, source[start:end], replacement))
        edits = tuple(edits)
    elif have_assign and assign is not None:
        end = _stmt_end(source, assign)
        edits = ((end, end, '', text + '\n'),)
    else:
        return TriadCommit(
            (), None,
            refusal=f'{name} has no insert() to place set_pose after. '
                    f'Nothing was moved.',
            warning=warning)
    # Preview is the matrix the written set_pose produces, so a re-run
    # matches it. ``_apply_pending`` is what the drag showed.
    written = _set_pose_matrix(tx, ty, tz, rx, ry, rz)
    if not np.allclose(written, preview, atol=1e-9, rtol=0.0):
        preview = written
    return TriadCommit(edits, written, warning=warning)


def _apply_pending(matrix, translate_mm, rotate_deg, rotate_axis,
                   rotation=None):
    out = np.array(matrix, dtype=np.float64, copy=True)
    origin = out[:3, 3].copy()
    if rotation is not None:
        spin = np.asarray(rotation, dtype=np.float64).reshape(3, 3)
        out[:3, :3] = spin @ out[:3, :3]
        out[:3, 3] = origin
    elif rotate_axis in ('x', 'y', 'z') and abs(float(rotate_deg or 0.0)) > 1e-15:
        radians = math.radians(float(rotate_deg))
        spin = {'x': _rot_x, 'y': _rot_y, 'z': _rot_z}[rotate_axis](radians)
        out[:3, :3] = spin @ out[:3, :3]
        out[:3, 3] = origin
    delta = np.asarray(translate_mm, dtype=np.float64).reshape(3) / 1000.0
    if float(np.linalg.norm(delta)) > 0.0:
        shift = np.eye(4)
        shift[:3, 3] = delta
        out = shift @ out
    return out


def _pose_arguments(matrix) -> tuple[str, str, str, str, str, str]:
    tx, ty, tz = (float(v) * 1000.0 for v in matrix[:3, 3])
    rx, ry, rz = _euler_deg(matrix[:3, :3])
    return tuple(
        _norm_neg_zero(format_magnitude(v))
        for v in (tx, ty, tz, rx, ry, rz)
    )


def _norm_neg_zero(text: str) -> str:
    return '0.0' if text == '-0.0' else text


def _euler_deg(rotation) -> tuple[float, float, float]:
    """Degrees for ``Rx @ Ry @ Rz``, matching ``PartInstance.set_pose``."""
    sy = float(np.clip(rotation[0, 2], -1.0, 1.0))
    ry = math.degrees(math.asin(sy))
    cy = math.cos(math.radians(ry))
    if abs(cy) > 1e-8:
        rz = math.degrees(math.atan2(-rotation[0, 1], rotation[0, 0]))
        rx = math.degrees(math.atan2(-rotation[1, 2], rotation[2, 2]))
    else:
        rz = math.degrees(math.atan2(rotation[1, 0], rotation[1, 1]))
        rx = 0.0
    return (rx, ry, rz)


def _set_pose_matrix(tx, ty, tz, rx, ry, rz) -> np.ndarray:
    from kenforma.units import degree, mm
    inst = PartInstance('preview', Path('.'), None, None)
    inst.set_pose(
        float(tx) * mm, float(ty) * mm, float(tz) * mm,
        float(rx) * degree, float(ry) * degree, float(rz) * degree)
    return np.array(inst.transform, dtype=np.float64, copy=True)


def _matrix_of(calls, translate_mm=None, rotate_axis=None, rotate_deg=None,
               edit=None):
    from kenforma.units import degree, mm
    inst = PartInstance('preview', Path('.'), None, None)
    for _stmt, call in calls:
        kind = call.func.attr
        touched = edit is None or call is edit
        if kind == 'translate':
            values = [_length_mm(arg) for arg in call.args[:3]]
            if touched and translate_mm is not None:
                values = [values[i] + float(translate_mm[i]) for i in range(3)]
            inst.translate(values[0] * mm, values[1] * mm, values[2] * mm)
        elif kind in _ROTATE:
            angle = _angle_deg(call.args[0]) if call.args else 0.0
            if touched and rotate_axis and kind == f'rotate_{rotate_axis}':
                angle += float(rotate_deg or 0.0)
            getattr(inst, kind)(angle * degree)
        elif kind == 'set_pose':
            nums, angles = _set_pose_slots(call)
            if touched and translate_mm is not None and rotate_deg is None:
                nums = [nums[i] + float(translate_mm[i]) for i in range(3)]
            inst.set_pose(
                nums[0] * mm, nums[1] * mm, nums[2] * mm,
                angles[0] * degree, angles[1] * degree, angles[2] * degree)
    return np.array(inst.transform, dtype=np.float64, copy=True)


def _length_mm(node) -> float:
    magnitude, unit = _literal(node)
    from kenforma.ui.dimension_drag import _mm_per_unit
    per = _mm_per_unit(unit)
    if per is None:
        raise ValueError(unit)
    return magnitude * per


def _angle_deg(node) -> float:
    magnitude, unit = _literal(node)
    import kenforma.units as units
    measure = getattr(units, unit, None)
    if measure is None:
        raise ValueError(unit)
    return float(units.Q_(magnitude, measure).to('degree').magnitude)


def _literal(node):
    """``(magnitude, unit name)`` for ``<number> * unit``."""
    value = node
    sign = 1.0
    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
        sign = -1.0
        value = value.operand
    if not isinstance(value, ast.BinOp) or not isinstance(value.op, ast.Mult):
        raise ValueError('expression')
    pairs = ((value.left, value.right), (value.right, value.left))
    for number, unit in pairs:
        mag = _number(number)
        name = _unit_name(unit)
        if mag is None or name is None:
            continue
        return sign * mag, name
    raise ValueError('expression')


def _number(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _number(node.operand)
        return None if inner is None else -inner
    return None


def _unit_name(node) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _refuse_body_calls(source, calls) -> str | None:
    """U6 expression sentences, without refusing keyword presence.

    A body commit rewrites any existing call to the six-argument form,
    so keywords are allowed. A non-literal slot still refuses.
    """
    for _stmt, call in calls:
        for arg in call.args:
            refusal = _argument_refusal(source, arg)
            if refusal:
                return refusal
        for keyword in getattr(call, 'keywords', None) or ():
            refusal = _argument_refusal(source, keyword.value)
            if refusal:
                return refusal
    return None


def _set_pose_slots(call) -> tuple[list[float], list[float]]:
    """``(tx, ty, tz)`` mm and ``(rx, ry, rz)`` deg from a ``set_pose`` call."""
    nums = [0.0, 0.0, 0.0]
    angles = [0.0, 0.0, 0.0]
    for i, arg in enumerate(call.args[:3]):
        nums[i] = _length_mm(arg)
    for i in range(3):
        if i + 3 < len(call.args):
            angles[i] = _angle_deg(call.args[i + 3])
    names_t = (('tx', 'x'), ('ty', 'y'), ('tz', 'z'))
    names_r = (('rx',), ('ry',), ('rz',))
    for keyword in getattr(call, 'keywords', None) or ():
        name = keyword.arg
        if name is None:
            continue
        for i, aliases in enumerate(names_t):
            if name in aliases:
                nums[i] = _length_mm(keyword.value)
        for i, aliases in enumerate(names_r):
            if name in aliases:
                angles[i] = _angle_deg(keyword.value)
    return nums, angles


def _refuse_calls(source, calls, translate_mm, rotate_axis) -> str | None:
    """A sentence when a placement argument is not ``<number> * unit``.

    Checked before any preview, so a variable in another slot, a bare
    ``0``, or a keyword cannot raise out of the commit.
    """
    index = None
    if rotate_axis in ('x', 'y', 'z'):
        index = 0
    else:
        for slot, delta in enumerate(translate_mm):
            if abs(float(delta)) > 1e-12:
                index = slot
                break
    for _stmt, call in calls:
        refusal = _keyword_refusal(source, call, index)
        if refusal:
            return refusal
        for arg in call.args:
            refusal = _argument_refusal(source, arg)
            if refusal:
                return refusal
    return None


_SLOT_NAMES = (
    ('x', 'dx', 'tx'),
    ('y', 'dy', 'ty'),
    ('z', 'dz', 'tz'),
)


def _keyword_refusal(source, call, index) -> str | None:
    if not getattr(call, 'keywords', None):
        return None
    chosen = None
    if index is not None and 0 <= index < len(_SLOT_NAMES):
        for keyword in call.keywords:
            if keyword.arg in _SLOT_NAMES[index]:
                chosen = keyword
                break
    if chosen is None:
        chosen = call.keywords[0]
    label = chosen.arg or 'that argument'
    line = getattr(getattr(chosen, 'value', None), 'lineno', None)
    if line is None:
        line = getattr(call, 'lineno', '?')
    return (
        f"Move can't edit keyword arguments yet ({label}= on line {line}). "
        f"Nothing was moved.")


def _argument_refusal(source, node) -> str | None:
    if node is None:
        return 'That argument is an expression. Nothing was moved.'
    try:
        _literal(node)
    except (ValueError, AttributeError):
        return _expression_sentence(source, node)
    return None


def _expression_sentence(source, node) -> str:
    segment = node.id if isinstance(node, ast.Name) else None
    if not segment:
        try:
            segment = ast.get_source_segment(source, node)
        except (TypeError, ValueError, AttributeError):
            segment = None
    segment = segment or 'expression'
    line = getattr(node, 'lineno', '?')
    if _is_bare_number(node):
        return (
            f'{segment} on line {line} has no unit, so Move can\'t edit it. '
            f'Nothing was moved.')
    return f'{segment} on line {line} is an expression. Nothing was moved.'


def _is_bare_number(node) -> bool:
    """A numeric literal with no unit, such as a bare ``0``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return _is_bare_number(node.operand)
    return False


def _add_length(source: str, node, delta_mm: float):
    if node is None:
        return 'That argument is an expression. Nothing was moved.'
    refusal = _refuse_argument(source, node)
    if refusal:
        return refusal
    try:
        old = _length_mm(node)
        _mag, unit = _literal(node)
    except ValueError:
        segment = ast.get_source_segment(source, node) or 'expression'
        return (f'{segment} on line {getattr(node, "lineno", "?")} '
                f'is an expression. Nothing was moved.')
    from kenforma.ui.dimension_drag import _mm_per_unit
    per = _mm_per_unit(unit) or 1.0
    return _replace_number(source, node, (old + delta_mm) / per)


def _add_angle(source: str, node, delta_deg: float):
    if node is None:
        return 'That argument is an expression. Nothing was moved.'
    refusal = _refuse_argument(source, node)
    if refusal:
        return refusal
    try:
        old = _angle_deg(node)
        _mag, unit = _literal(node)
    except ValueError:
        segment = ast.get_source_segment(source, node) or 'expression'
        return (f'{segment} on line {getattr(node, "lineno", "?")} '
                f'is an expression. Nothing was moved.')
    import kenforma.units as units
    measure = getattr(units, unit, None)
    per = float(units.Q_(1.0, measure).to('degree').magnitude) if measure else 1.0
    return _replace_number(source, node, (old + delta_deg) / per)


def _refuse_argument(source: str, node) -> str | None:
    if isinstance(node, ast.Name):
        return (f'{node.id} on line {node.lineno} is an expression. '
                f'Nothing was moved.')
    if isinstance(node, ast.BinOp) and not isinstance(node.op, ast.Mult):
        segment = ast.get_source_segment(source, node) or 'expression'
        return (f'{segment} on line {node.lineno} is an expression. '
                f'Nothing was moved.')
    return None


def _replace_number(source: str, node, magnitude: float):
    number = _number_node(node)
    if number is None:
        segment = ast.get_source_segment(source, node) or 'expression'
        return (f'{segment} on line {getattr(node, "lineno", "?")} '
                f'is an expression. Nothing was moved.')
    start, end = _node_span(source, number)
    text = format_magnitude(magnitude)
    return (start, end, source[start:end], text)


def _number_node(node):
    value = node
    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
        value = value.operand
    if not isinstance(value, ast.BinOp):
        return None
    for side in (value.left, value.right):
        if _number(side) is not None and not isinstance(side, ast.UnaryOp):
            return side
        if isinstance(side, ast.UnaryOp) and _number(side) is not None:
            return side
    return None


def _node_span(source: str, node) -> tuple[int, int]:
    lines = source.splitlines(keepends=True)
    start = sum(len(lines[i]) for i in range(node.lineno - 1)) + node.col_offset
    end = sum(len(lines[i]) for i in range(node.end_lineno - 1)) + node.end_col_offset
    return start, end


def _stmt_start(source: str, stmt) -> int:
    lines = source.splitlines(keepends=True)
    return sum(len(lines[i]) for i in range(stmt.lineno - 1))


def _stmt_end(source: str, stmt) -> int:
    lines = source.splitlines(keepends=True)
    # Through the newline that ends the statement, when there is one.
    end = sum(len(lines[i]) for i in range(stmt.end_lineno - 1))
    end += stmt.end_col_offset
    if stmt.end_lineno - 1 < len(lines) and end < sum(
            len(lines[i]) for i in range(stmt.end_lineno)):
        # Include the rest of the physical line so a trailing comment
        # on a placement call is replaced with the call.
        end = sum(len(lines[i]) for i in range(stmt.end_lineno))
    return end


def _rot_x(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)


def _rot_y(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)


def _rot_z(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)
