"""
kenforma.ui.product_mechanical_mate
===================================
Ctrl+K Mechanical Mate… — spec, validation and emit. No Qt.

One form for the four mates ``Assembly.mate_gear`` / ``mate_screw`` /
``mate_limit_distance`` / ``mate_limit_angle`` add: a Type, the First
and Second component each with an axis (Gear, Screw) or a face (Limit
distance, Limit angle), and two values (tooth counts, a pitch, or a
Min / Max range) with Reverse / Left-hand for Gear / Screw. The
components seed from ``window.selection`` (pick order, one face per
component; a picked ``+Z`` / ``-Z`` face seeds the ``Z`` axis).

Validation is live and plain: fields first, then a build-only check
that runs the kernel's own ``kenforma.assembly.mechanical.build_*``
on the live instances (nothing is recorded or solved). OK runs a
``copy.deepcopy`` preflight with the real ``mate_*`` call and
``solve_assembly``, then appends one line after the last top-level
statement (one undo step), rebuilds, and verifies the named mate
settled with cache and checkpoints off; a failure rolls the edit back.
"""

from __future__ import annotations

import ast
import copy
import math
from dataclasses import dataclass

from kenforma.ui.mate_emit import _assembly_name, existing_mate_names
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_pipe_run import file_unit, parse_number, unit_label
from kenforma.ui.product_symmetric_mate import (
    _roll_back,
    _show_window_error,
    _show_window_ok,
    _verify_edited_source,
    _write_edit,
    current_assembly,
)
from kenforma.ui.product_width_mate import (
    CANONICAL_FACES,
    _file_path_of,
    _first_error,
    instance_rows,
    instance_variable_map,
)
from kenforma.ui.sketch_emit import SourceEdit


KEY = 'mechanical_mate'
KEY_MECHANICAL_MATE = KEY
TITLE = 'Mechanical Mate\u2026'
KEYWORDS = (
    'mechanical mate', 'gear mate', 'gear', 'screw mate', 'lead screw',
    'limit mate', 'limit distance', 'limit angle', 'travel limit',
)
GROUP = 'Assembly'
CTX = 'assembly'
OBJECT_NAME = 'mechanicalMateDialog'
OK_TOOLTIP = 'Add the mate to the assembly file and re-solve (one undo step).'
HOST_FALLBACK = 'asm'
RESIDUAL_LIMIT = 1e-6

GEAR, SCREW, LIMIT_DISTANCE, LIMIT_ANGLE = (
    'gear', 'screw', 'limit_distance', 'limit_angle')
KINDS = (
    ('Gear', GEAR), ('Screw', SCREW),
    ('Limit distance', LIMIT_DISTANCE), ('Limit angle', LIMIT_ANGLE),
)
AXIS_KINDS = frozenset((GEAR, SCREW))
AXES = ('X', 'Y', 'Z')
_METHOD = {
    GEAR: 'mate_gear', SCREW: 'mate_screw',
    LIMIT_DISTANCE: 'mate_limit_distance', LIMIT_ANGLE: 'mate_limit_angle',
}
_WORD = {GEAR: 'gear', SCREW: 'screw', LIMIT_DISTANCE: 'limit distance',
         LIMIT_ANGLE: 'limit angle'}

ASSEMBLY_ONLY = (
    'Mechanical Mate works on an assembly. Open an assembly document first.'
)
NEED_RUN = 'Run the assembly (F5) so its components are known.'
NEED_TWO_PARTS = (
    'Mechanical Mate needs two components that each have their own '
    'variable in the script. Insert another part with name= and its own '
    'variable, then reopen Mechanical Mate\u2026'
)
NEED_COMPONENTS = 'Choose the First and the Second component.'
SAME_PART = (
    'The First and Second component are both {name}. Choose two '
    'different components.'
)
NEED_AXIS = 'Choose an axis on each component.'
NEED_FACE = 'Choose a face on each component.'
UNKNOWN_REF = "{name} has no {what} called '{ref}'. Choose another."
NOT_CYLINDER = (
    "'{ref}' on {name} is not round, so it has no axis. Choose X, Y or Z, "
    "or pick a round face."
)
NEED_TEETH = 'Type the number of teeth on each gear.'
BAD_TEETH = 'Tooth counts must be whole numbers of 1 or more.'
BAD_PITCH = (
    'Pitch must be a distance greater than 0 {unit}: how far the nut '
    'moves in one turn.'
)
BAD_LIMIT = '{field} must be a number in {unit}.'
LIMIT_ORDER = 'Min must not be more than Max.'
ANGLE_RANGE = 'Angle limits must be between 0 and 180 degrees.'
NOT_BUILT = 'This pair cannot take a {kind} mate: {error}.'
NOT_WRITTEN = 'The mate was not added: {error}. Nothing was written.'
UNCHANGED = 'The mate was not added: {error}. The edit was rolled back.'
NOT_SETTLED = (
    'The {kind} mate between {a} and {b} did not settle. The edit was '
    'rolled back. Check the other mates on these components.'
)
NO_ASSEMBLY = 'This file has no Assembly to add a mate to.'
READY_GEAR = (
    '{b} turns {ratio} times as far as {a}, {sense}. Each gear still '
    'needs its own concentric mate to hold its axis. OK adds the mate '
    '(one undo step).'
)
READY_SCREW = (
    '{b} slides {pitch} {unit} along {a}\u2019s {axis} axis for each turn '
    '({hand}) and stays on that axis. OK adds the mate (one undo step).'
)
READY_LIMIT_DISTANCE = (
    'Keeps {b} ({fb}) between {lo} and {hi} {unit} from {a} ({fa}). '
    'Inside that range it moves freely. OK adds the mate (one undo step).'
)
READY_LIMIT_ANGLE = (
    'Keeps the angle between {a} ({fa}) and {b} ({fb}) between {lo} and '
    '{hi} degrees. Inside that range it turns freely. OK adds the mate '
    '(one undo step).'
)
ADDED = 'Added {call} at line {line}.'


@dataclass(frozen=True)
class MechanicalMateSpec:
    """What Mechanical Mate… writes. Values in the form's units."""

    kind: str
    inst_a: str
    ref_a: str
    inst_b: str
    ref_b: str
    value_a: float
    value_b: float
    reverse: bool = False
    unit: str = 'mm'


# -- options and seed ----------------------------------------------------------

def kind_of(label_or_kind: str) -> str:
    text = str(label_or_kind or '').strip()
    for label, kind in KINDS:
        if text in (label, kind):
            return kind
    return ''


def axis_for_face(face: str) -> str:
    """``'+Z'`` / ``'-Z'`` -> ``'Z'``; any other name is kept (a round face)."""
    text = str(face or '').strip()
    if len(text) == 2 and text[0] in '+-' and text[1] in AXES:
        return text[1]
    return text


def ref_rows(kind: str, seeded: str = '') -> tuple:
    """Reference choices for ``kind``: canonical first, a seeded name last."""
    base = AXES if kind in AXIS_KINDS else CANONICAL_FACES
    seeded = axis_for_face(seeded) if kind in AXIS_KINDS else str(
        seeded or '').strip()
    if seeded and seeded not in base:
        return tuple(base) + (seeded,)
    return tuple(base)


def default_ref(kind: str, seeded: str = '') -> str:
    seeded = str(seeded or '').strip()
    if kind in AXIS_KINDS:
        return axis_for_face(seeded) or 'Z'
    return seeded or '+Z'


def seed_from_selection(selection, rows=()) -> tuple:
    """``(inst_a, face_a, inst_b, face_b)`` from picks, oldest first.

    One face per component (its first pick). Components missing from
    the picks fall back to the first unused ``rows`` names, so the
    Second never repeats the First when there is another component.
    """
    names = [str(r[1] if isinstance(r, (tuple, list)) else r) for r in rows]
    picked: list[tuple[str, str]] = []
    try:
        items = list(selection or ()) if not isinstance(
            selection, (str, bytes)) else []
    except TypeError:
        items = []
    for item in items:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        inst = str(item[0] or '').strip()
        face = str(item[1] or '').strip()
        if inst and (not names or inst in names) and inst not in (
                p[0] for p in picked):
            picked.append((inst, face))
    for name in names:
        if len(picked) >= 2:
            break
        if name not in (p[0] for p in picked):
            picked.append((name, ''))
    while len(picked) < 2:
        picked.append(('', ''))
    return picked[0][0], picked[0][1], picked[1][0], picked[1][1]


def mechanical_mate_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if len(instance_variable_map(current_source(window))) < 2:
        return NEED_TWO_PARTS
    if current_assembly(window) is None:
        return NEED_RUN
    return ''


def mechanical_mate_command_enabled(window) -> bool:
    return mechanical_mate_disabled_reason(window) == ''


def window_unit(window) -> str:
    return file_unit(window) if window is not None else 'mm'


def value_unit(kind: str, length: str) -> str:
    return 'degree' if kind == LIMIT_ANGLE else (length or 'mm')


# -- validation ----------------------------------------------------------------

def _instance(assembly, name: str):
    for inst in getattr(assembly, 'instances', ()) or ():
        if str(getattr(inst, 'name', '')) == name:
            return inst
    return None


def _whole(text):
    value = parse_number(text)
    if value is None:
        return None, False
    if not float(value).is_integer() or value < 1:
        return None, True
    return int(value), True


def _quantity(value: float, unit: str):
    from kenforma.units import Q_
    unit = {'m': 'meter', 'in': 'inch', 'um': 'micrometer'}.get(unit, unit)
    return Q_(float(value), unit)


def _si(value: float, unit: str) -> float:
    if unit == 'degree':
        return math.radians(float(value))
    return float(_quantity(value, unit).to('meter').magnitude)


def _strip_kernel(text: str) -> str:
    """``'Assembly.mate_gear: x.'`` -> ``'x'`` (one stop added by the caller)."""
    raw = str(text or '').strip() or 'the mate could not be built'
    head, sep, tail = raw.partition(': ')
    if sep and '.' in head and ' ' not in head:
        raw = tail.strip()
    return raw.rstrip('.')


def resolve_refs(assembly, spec: MechanicalMateSpec):
    """``(ref_a, ref_b)`` on the given assembly, or a plain refusal string."""
    out = []
    for inst_name, ref in ((spec.inst_a, spec.ref_a), (spec.inst_b, spec.ref_b)):
        inst = _instance(assembly, inst_name)
        if inst is None:
            return NEED_RUN
        try:
            if spec.kind in AXIS_KINDS:
                out.append(inst.axis(ref))
            else:
                out.append(inst.face(ref))
        except Exception as exc:  # noqa: BLE001 - kernel refusal → plain copy
            if spec.kind in AXIS_KINDS and 'plane' in str(exc):
                return NOT_CYLINDER.format(ref=ref, name=inst_name)
            return UNKNOWN_REF.format(
                name=inst_name, ref=ref,
                what='axis' if spec.kind in AXIS_KINDS else 'face')
    return tuple(out)


def build_check(assembly, spec: MechanicalMateSpec) -> str:
    """Build-only kernel check on the live instances; nothing is recorded.

    Runs ``kenforma.assembly.mechanical.build_*`` (what ``Assembly.mate_*``
    records) so a kernel refusal shows before OK. ``''`` when it builds.
    """
    from kenforma.assembly import mechanical as mech
    refs = resolve_refs(assembly, spec)
    if isinstance(refs, str):
        return refs
    a, b = refs
    try:
        if spec.kind == GEAR:
            mech.build_gear(a, b, int(spec.value_a), int(spec.value_b),
                            bool(spec.reverse), '')
        elif spec.kind == SCREW:
            mech.build_screw(a, b, _si(spec.value_a, spec.unit),
                             bool(spec.reverse), '')
        elif spec.kind == LIMIT_DISTANCE:
            mech.build_limit_distance(a, b, _si(spec.value_a, spec.unit),
                                      _si(spec.value_b, spec.unit), '')
        else:
            mech.build_limit_angle(a, b, _si(spec.value_a, 'degree'),
                                   _si(spec.value_b, 'degree'), '')
    except Exception as exc:  # noqa: BLE001
        return NOT_BUILT.format(kind=_WORD[spec.kind],
                                error=_strip_kernel(str(exc)))
    return ''


def validate_mechanical_mate(*, kind='', inst_a='', ref_a='', inst_b='',
                             ref_b='', value_a='', value_b='', reverse=False,
                             unit='mm', assembly=None) -> tuple:
    """``(spec, error)``; ``spec`` is ``None`` when OK must stay off."""
    kind = kind_of(kind)
    inst_a, inst_b = str(inst_a or '').strip(), str(inst_b or '').strip()
    ref_a, ref_b = str(ref_a or '').strip(), str(ref_b or '').strip()
    if not kind or not inst_a or not inst_b:
        return None, NEED_COMPONENTS
    if inst_a == inst_b:
        return None, SAME_PART.format(name=inst_a)
    if not ref_a or not ref_b:
        return None, NEED_AXIS if kind in AXIS_KINDS else NEED_FACE
    shown = unit_label(value_unit(kind, unit))
    if kind == GEAR:
        (ta, got_a), (tb, got_b) = _whole(value_a), _whole(value_b)
        if not got_a or not got_b:
            return None, NEED_TEETH
        if ta is None or tb is None:
            return None, BAD_TEETH
        values = (float(ta), float(tb))
    elif kind == SCREW:
        pitch = parse_number(value_a)
        if pitch is None or not math.isfinite(pitch) or pitch <= 0.0:
            return None, BAD_PITCH.format(unit=shown)
        values = (float(pitch) + 0.0, 0.0)
    else:
        parsed = []
        for field, text in (('Min', value_a), ('Max', value_b)):
            number = parse_number(text)
            if number is None or not math.isfinite(number):
                return None, BAD_LIMIT.format(field=field, unit=shown)
            parsed.append(float(number) + 0.0)
        if kind == LIMIT_ANGLE and not all(0.0 <= v <= 180.0 for v in parsed):
            return None, ANGLE_RANGE
        if parsed[0] > parsed[1]:
            return None, LIMIT_ORDER
        values = tuple(parsed)
    spec = MechanicalMateSpec(
        kind, inst_a, ref_a, inst_b, ref_b, values[0], values[1],
        bool(reverse) if kind in AXIS_KINDS else False, unit or 'mm')
    if assembly is None:
        return None, NEED_RUN
    error = build_check(assembly, spec)
    if error:
        return None, error
    return spec, ''


def _shown(value: float) -> str:
    v = float(value) + 0.0
    return str(int(v)) if v.is_integer() else format(v, '.10g')


def ready_note(spec: MechanicalMateSpec) -> str:
    a, b = spec.inst_a, spec.inst_b
    if spec.kind == GEAR:
        ratio = spec.value_a / spec.value_b
        return READY_GEAR.format(
            a=a, b=b, ratio=format(ratio, '.4g'),
            sense='the same way' if spec.reverse else 'the other way')
    if spec.kind == SCREW:
        return READY_SCREW.format(
            a=a, b=b, pitch=_shown(spec.value_a), unit=unit_label(spec.unit),
            axis=spec.ref_a,
            hand='left-hand' if spec.reverse else 'right-hand')
    if spec.kind == LIMIT_DISTANCE:
        return READY_LIMIT_DISTANCE.format(
            a=a, b=b, fa=spec.ref_a, fb=spec.ref_b, lo=_shown(spec.value_a),
            hi=_shown(spec.value_b), unit=unit_label(spec.unit))
    return READY_LIMIT_ANGLE.format(
        a=a, b=b, fa=spec.ref_a, fb=spec.ref_b, lo=_shown(spec.value_a),
        hi=_shown(spec.value_b))


# -- source --------------------------------------------------------------------

def next_mate_name(source: str, kind: str) -> str:
    existing = set(existing_mate_names(source or ''))
    base = kind if kind else 'mate'
    if base not in existing:
        return base
    n = 2
    while f'{base}_{n}' in existing:
        n += 1
    return f'{base}_{n}'


def format_mechanical_mate_call(spec: MechanicalMateSpec, var_a: str,
                                var_b: str, name: str, *, host: str,
                                spelling: str = '') -> str:
    method = _METHOD[spec.kind]
    pick = 'axis' if spec.kind in AXIS_KINDS else 'face'
    head = (f'{host}.{method}({var_a}.{pick}({spec.ref_a!r}), '
            f'{var_b}.{pick}({spec.ref_b!r}), ')
    rev = ', reverse=True' if spec.reverse else ''
    if spec.kind == GEAR:
        args = f'{int(spec.value_a)}, {int(spec.value_b)}{rev}'
    elif spec.kind == SCREW:
        args = f'{_shown(spec.value_a)} * {spelling}{rev}'
    else:
        args = (f'{_shown(spec.value_a)} * {spelling}, '
                f'{_shown(spec.value_b)} * {spelling}')
    return f'{head}{args}, name={name!r})'


def plan_mechanical_mate(source: str, spec: MechanicalMateSpec):
    """``SourceEdit`` appending one mate line (plus a unit import), or a refusal."""
    from kenforma.ui._source_rewrite import ensure_unit_import
    if spec is None:
        return Refusal(NOT_WRITTEN.format(error='the form is not complete'))
    try:
        tree = ast.parse(source or '')
    except SyntaxError:
        return Refusal(NOT_WRITTEN.format(error='the script does not parse'))
    host = _assembly_name(tree)
    if host is None:
        return Refusal(NO_ASSEMBLY)
    from kenforma.ui.mate_emit import instance_variables
    variables = instance_variables(tree)
    var_a, var_b = variables.get(spec.inst_a), variables.get(spec.inst_b)
    if not var_a or not var_b:
        return Refusal(NEED_TWO_PARTS)
    text, spelling = source, ''
    if spec.kind != GEAR:
        got = ensure_unit_import(source, value_unit(spec.kind, spec.unit))
        if isinstance(got, Refusal):
            return got
        text, spelling = got
    name = next_mate_name(source, spec.kind)
    call = format_mechanical_mate_call(spec, var_a, var_b, name, host=host,
                                       spelling=spelling)
    body = text if (not text or text.endswith('\n')) else text + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=body + call + '\n', call_line=call_line,
        summary=ADDED.format(call=call, line=call_line), base=source)


def preflight_mechanical_mate(assembly, spec: MechanicalMateSpec,
                              name: str) -> str:
    """Deepcopy + the real ``mate_*`` call + ``solve_assembly``. ``''`` if OK."""
    if assembly is None:
        return 'the assembly is missing'
    try:
        clone = copy.deepcopy(assembly)
        refs = resolve_refs(clone, spec)
        if isinstance(refs, str):
            return refs.rstrip('.')
        a, b = refs
        method = getattr(clone, _METHOD[spec.kind])
        if spec.kind == GEAR:
            method(a, b, int(spec.value_a), int(spec.value_b),
                   reverse=bool(spec.reverse), name=name)
        elif spec.kind == SCREW:
            method(a, b, _quantity(spec.value_a, spec.unit),
                   reverse=bool(spec.reverse), name=name)
        else:
            unit = value_unit(spec.kind, spec.unit)
            method(a, b, _quantity(spec.value_a, unit),
                   _quantity(spec.value_b, unit), name=name)
        from kenforma.assembly.solver import solve_assembly
        solve_assembly(clone)
    except Exception as exc:  # noqa: BLE001
        return _strip_kernel(str(exc) or exc.__class__.__name__)
    return ''


def mate_residual(result, name: str):
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        solve = getattr(getattr(result, 'assembly', None), '_last_solve', None)
    residuals = getattr(solve, 'residuals', None) or {}
    if name not in residuals:
        return None
    try:
        return float(residuals[name])
    except (TypeError, ValueError):
        return None


def did_not_settle(result, name: str) -> bool:
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        solve = getattr(getattr(result, 'assembly', None), '_last_solve', None)
    if solve is None or not getattr(solve, 'converged', False):
        return True
    residual = mate_residual(result, name)
    return residual is None or residual > RESIDUAL_LIMIT


def apply_mechanical_mate_to_window(window, spec: MechanicalMateSpec):
    """Preflight, one write, rebuild, cache-off verify; roll back on failure."""
    from kenforma.ui.rebuild_after_edit import run_after_edit
    if not window_is_assembly(window):
        refused = Refusal(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = plan_mechanical_mate(source, spec)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    name = next_mate_name(source, spec.kind)
    pre = preflight_mechanical_mate(current_assembly(window), spec, name)
    if pre:
        refused = Refusal(NOT_WRITTEN.format(error=pre))
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    if not _write_edit(window, source, edit):
        refused = Refusal(NOT_WRITTEN.format(
            error='the editor rejected the write'))
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(window, source, edit, prior_dirty, UNCHANGED.format(
            error=_strip_kernel(outcome.message or 'rebuild failed')),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=False)
    except Exception as exc:  # noqa: BLE001
        return _roll_back(window, source, edit, prior_dirty, UNCHANGED.format(
            error=_strip_kernel(str(exc))))
    if verified is None or not getattr(verified, 'success', False):
        return _roll_back(window, source, edit, prior_dirty, UNCHANGED.format(
            error=_strip_kernel(_first_error(verified) or 'rebuild failed')))
    if did_not_settle(verified, name):
        return _roll_back(window, source, edit, prior_dirty, NOT_SETTLED.format(
            kind=_WORD[spec.kind], a=spec.inst_a, b=spec.inst_b))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_mechanical_mate(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_mechanical_mate_dialog import (
            open_mechanical_mate_dialog,
        )
        return open_mechanical_mate_dialog(window)
    return _run


__all__ = (
    'ADDED', 'ANGLE_RANGE', 'ASSEMBLY_ONLY', 'AXES', 'AXIS_KINDS',
    'BAD_LIMIT', 'BAD_PITCH', 'BAD_TEETH', 'CTX', 'GEAR', 'GROUP', 'KEY',
    'KEYWORDS', 'KEY_MECHANICAL_MATE', 'KINDS', 'LIMIT_ANGLE',
    'LIMIT_DISTANCE', 'LIMIT_ORDER', 'MechanicalMateSpec', 'NEED_AXIS',
    'NEED_COMPONENTS', 'NEED_FACE', 'NEED_RUN', 'NEED_TEETH',
    'NEED_TWO_PARTS', 'NOT_BUILT', 'NOT_CYLINDER', 'NOT_SETTLED',
    'NOT_WRITTEN', 'NO_ASSEMBLY', 'OBJECT_NAME', 'OK_TOOLTIP', 'SAME_PART',
    'SCREW', 'TITLE', 'UNCHANGED', 'UNKNOWN_REF',
    'apply_mechanical_mate_to_window', 'axis_for_face',
    'bind_mechanical_mate', 'build_check', 'current_assembly',
    'default_ref', 'did_not_settle', 'format_mechanical_mate_call',
    'instance_rows', 'kind_of', 'mate_residual',
    'mechanical_mate_command_enabled', 'mechanical_mate_disabled_reason',
    'next_mate_name', 'plan_mechanical_mate', 'preflight_mechanical_mate',
    'ready_note', 'ref_rows', 'resolve_refs', 'seed_from_selection',
    'validate_mechanical_mate', 'value_unit', 'window_unit',
)
