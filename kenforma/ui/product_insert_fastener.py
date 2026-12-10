"""
kenforma.ui.product_insert_fastener
===================================
Ctrl+K Insert Fastener… — spec, validation, emit. No Qt.

UI for the shipped ``Assembly.insert_fastener`` (#4488 and later). The
dialog collects an :class:`InsertFastenerSpec`: a component that has its
own variable in the script, one of that component's holes (a feature
whose ``hole_role`` is ``'bore'``), a catalogue standard, a size the
catalogue lists for that standard, a length for a screw (none for a
washer) and an optional instance name. All choices come from
``kenforma.fasteners`` data, so no new size or standard can be typed.

Preview never touches the live assembly: :func:`preflight_insert_fastener`
runs the real ``insert_fastener`` and ``solve_assembly`` on a
``copy.deepcopy``, so the kernel's own refusals (a washer or head wider
than the counterbore, a taken instance name) keep OK off. OK appends one
``host.insert_fastener(...)`` line after the last statement, rebuilds,
then re-runs the edited source with cache and checkpoints off and checks
that the fastener's three seat mates settled; any failure rolls back.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass

from kenforma.ui.mate_emit import _assembly_name
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_symmetric_mate import (
    _file_path_of,
    _first_error,
    _roll_back,
    _show_window_error,
    _show_window_ok,
    _verify_edited_source,
    _write_edit,
    current_assembly,
    format_exception,
    instance_variable_map,
)
from kenforma.ui.rebuild_after_edit import run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse


KEY_INSERT_FASTENER = 'insert_fastener'
TITLE_INSERT_FASTENER = 'Insert Fastener\u2026'
# No 'bod', 'mate', 'hole' or standard-number keyword: those queries keep
# main's top-1. 'as' and 'fas'..'fastener' move here (title words).
INSERT_FASTENER_KEYWORDS = (
    'fastener', 'screw', 'cap screw', 'socket head', 'button head',
    'washer',
)
OK_TOOLTIP = 'Insert the fastener into the hole and re-solve (one undo step).'
HOST_FALLBACK = 'asm'
RESIDUAL_LIMIT = 1e-6
SEAT_MATES = ('concentric', 'sense', 'seated')

STANDARD_TEXT = {
    'ISO4762': 'ISO 4762 socket head cap screw',
    'ISO7380': 'ISO 7380 button head screw',
    'ISO7089': 'ISO 7089 washer',
    'ISO7092': 'ISO 7092 small washer',
}

ASSEMBLY_ONLY = (
    'Insert Fastener works on an assembly. Open an assembly document first.')
NEED_RUN = 'Run the file (F5) so its components are known.'
NO_HOLE = (
    'No component has a hole to put a fastener in. Add a hole to a part '
    '(Hole…) and insert that part into this assembly first.')
NEED_HOLE = 'Pick the component and the hole.'
BAD_NAME = (
    'Name must start with a letter and use only letters, digits and _.')
NAME_TAKEN = (
    "A component is already named '{name}'. Choose another Name, or "
    'leave it blank for an automatic one.')
TOO_WIDE_WASHER = (
    "An {std} {size} washer is {d2} mm across, wider than {hole}'s "
    '{dia} mm counterbore. Choose ISO 7092 or a smaller size.')
TOO_WIDE_HEAD = (
    "An {std} {size} head is {dk} mm across, wider than {hole}'s "
    '{dia} mm counterbore. Choose a smaller size or another standard.')
NOT_SETTLED = (
    "{name} did not seat in {inst}'s hole {hole}: the assembly did not "
    'settle. Nothing was written.')
NOT_SETTLED_AFTER = (
    "{name} did not seat in {inst}'s hole {hole}: the assembly did not "
    'settle. The edit was rolled back.')
NOT_WRITTEN = 'The fastener was not added: {error}. Nothing was written.'
UNCHANGED = 'The fastener was not added: {error}. The edit was rolled back.'
READY_SCREW = (
    "Seats an {std} {size}\u00d7{length} mm screw as {name} in {inst}'s "
    'hole {hole}{on}, on the hole axis with its head out, so it moves '
    'with {inst}.')
READY_WASHER = (
    "Seats an {std} {size} washer as {name} in {inst}'s hole {hole}{on}, "
    'on the hole axis, so it moves with {inst}.')
ON_TOP = ', on top of {below}'
ADDED_LINE = 'Added {call} at line {lineno}.'

_NAME_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_WASHER_RE = re.compile(
    r'^(\S+) (\S+) washer outer diameter ([0-9.]+) mm exceeds (.+) '
    r'counterbore diameter ([0-9.]+) mm\.$')
_HEAD_RE = re.compile(
    r'^(\S+) (\S+) head diameter ([0-9.]+) mm exceeds (.+) '
    r'counterbore diameter ([0-9.]+) mm\.$')
_TAKEN_RE = re.compile(r"^Instance '([^']*)' already exists in assembly\.$")


@dataclass(frozen=True)
class InsertFastenerSpec:
    """What Insert Fastener… will write."""

    instance: str
    hole: str
    standard: str = 'ISO4762'
    size: str = 'M3'
    length: float | None = None
    name: str = ''


# -- catalogue -------------------------------------------------------------

def standards() -> tuple:
    from kenforma.fasteners._data import STANDARDS
    return tuple(STANDARDS)


def is_washer(standard: str) -> bool:
    from kenforma.fasteners._data import WASHER_STANDARDS
    return str(standard) in WASHER_STANDARDS


def sizes_for(standard: str) -> tuple:
    from kenforma.fasteners._data import SIZES_BY_STANDARD
    return tuple(SIZES_BY_STANDARD.get(str(standard), ()))


def lengths_for(standard: str, size: str) -> tuple:
    """Catalogue lengths in mm for a screw, ``()`` for a washer."""
    from kenforma.fasteners._data import CATALOG
    if is_washer(standard):
        return ()
    row = CATALOG.get(str(standard), {}).get(str(size)) or {}
    return tuple(float(v) for v in row.get('lengths', ()) or ())


def standard_text(standard: str) -> str:
    return STANDARD_TEXT.get(str(standard), str(standard))


def _std_words(standard: str) -> str:
    text = str(standard)
    return f'ISO {text[3:]}' if text.startswith('ISO') else text


# -- holes and components --------------------------------------------------

def _hole_nodes(part) -> tuple:
    out = []
    for node in list(getattr(part, 'features', None) or ()):
        params = getattr(node, 'params', None) or {}
        if params.get('hole_role') == 'bore' and getattr(node, 'name', ''):
            out.append(node)
    return tuple(out)


def hole_names(part) -> tuple:
    """Bore hole feature names of ``part`` in feature order."""
    return tuple(str(node.name) for node in _hole_nodes(part))


def _hole_params(part, hole: str) -> dict:
    node = part.get_feature(hole) if part is not None else None
    return dict(getattr(node, 'params', None) or {})


def component_rows(window) -> tuple:
    """``(instance name, variable, hole names)`` for components with holes."""
    assembly = current_assembly(window)
    variables = instance_variable_map(current_source(window))
    if assembly is None or not variables:
        return ()
    rows = []
    for inst in list(getattr(assembly, 'instances', ()) or ()):
        name = str(getattr(inst, 'name', '') or '')
        if name not in variables:
            continue
        holes = hole_names(getattr(inst, 'part', None))
        if holes:
            rows.append((name, variables[name], holes))
    return tuple(rows)


def _hole_for_face(face: str, holes) -> str:
    """The listed hole a picked face identifier belongs to, else ''."""
    feature = str(face or '').strip().split('.', 1)[0]
    best = ''
    for hole in holes:
        if (feature == hole or feature.startswith(hole + '_')) \
                and len(hole) > len(best):
            best = hole
    return best


def seed_from_selection(selection, rows) -> tuple:
    """``(row index, hole index)`` from the first pick on a listed hole.

    Picks are read oldest first; the first ``(instance, face)`` pick whose
    face belongs to a hole of a listed component seeds both combos. A
    pick on a listed component off any hole seeds the component only.
    ``(0, 0)`` when nothing matches, ``(-1, -1)`` with no rows.
    """
    rows = tuple(rows)
    if not rows:
        return -1, -1
    fallback = None
    try:
        items = list(selection or ())
    except TypeError:
        items = []
    names = [row[0] for row in rows]
    for item in items:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        inst = str(item[0] or '').strip()
        if inst not in names:
            continue
        index = names.index(inst)
        hole = _hole_for_face(item[1], rows[index][2])
        if hole:
            return index, rows[index][2].index(hole)
        if fallback is None:
            fallback = (index, 0)
    return fallback or (0, 0)


def default_size(standard: str, part, hole: str) -> str:
    """The hole's own size when the standard lists it, else the first."""
    sizes = sizes_for(standard)
    if not sizes:
        return ''
    size = str(_hole_params(part, hole).get('hole_size') or '')
    return size if size in sizes else sizes[0]


def grip_mm(part, hole: str) -> float:
    """Hole depth below any counterbore, in mm (0 when unknown)."""
    params = _hole_params(part, hole)
    depth = params.get('hole_depth_si')
    if depth is None:
        return 0.0
    cbore = params.get('hole_counterbore_depth_si') or 0.0
    return max(0.0, (float(depth) - float(cbore)) * 1000.0)


def default_length(standard: str, size: str, part, hole: str):
    """Shortest catalogue length reaching through the grip, else the longest."""
    lengths = lengths_for(standard, size)
    if not lengths:
        return None
    grip = grip_mm(part, hole)
    for value in lengths:
        if value >= grip - 1e-9:
            return value
    return lengths[-1]


def insert_fastener_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None or not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if current_assembly(window) is None:
        return NEED_RUN
    if not component_rows(window):
        return NO_HOLE
    return ''


def insert_fastener_command_enabled(window) -> bool:
    return insert_fastener_disabled_reason(window) == ''


# -- validation and preflight ----------------------------------------------

def validate_insert_fastener(*, instance: str = '', hole: str = '',
                             standard: str = 'ISO4762', size: str = '',
                             length=None, name: str = '') -> tuple:
    """``(spec, error)``. Catalogue membership only; no kernel call."""
    instance = str(instance or '').strip()
    hole = str(hole or '').strip()
    if not instance or not hole:
        return None, NEED_HOLE
    standard = str(standard or '')
    if standard not in standards():
        return None, NEED_HOLE
    size = str(size or '')
    if size not in sizes_for(standard):
        return None, NEED_HOLE
    if is_washer(standard):
        length = None
    else:
        lengths = lengths_for(standard, size)
        try:
            length = float(length)
        except (TypeError, ValueError):
            length = None
        if length not in lengths:
            return None, NEED_HOLE
    name = str(name or '').strip()
    if name and not _NAME_RE.match(name):
        return None, BAD_NAME
    return InsertFastenerSpec(instance, hole, standard, size, length,
                              name), ''


def _mm(value) -> str:
    text = f'{float(value):.3f}'.rstrip('0').rstrip('.')
    return text or '0'


def plain_copy(error: str) -> str:
    """The kernel's refusal in the dialog's words."""
    text = str(error or '').strip()
    match = _WASHER_RE.match(text)
    if match:
        std, size, d2, hole, dia = match.groups()
        return TOO_WIDE_WASHER.format(std=_std_words(std), size=size,
                                      d2=d2, hole=hole, dia=dia)
    match = _HEAD_RE.match(text)
    if match:
        std, size, dk, hole, dia = match.groups()
        return TOO_WIDE_HEAD.format(std=_std_words(std), size=size,
                                    dk=dk, hole=hole, dia=dia)
    match = _TAKEN_RE.match(text)
    if match:
        return NAME_TAKEN.format(name=match.group(1))
    return NOT_WRITTEN.format(error=text.rstrip('.') or 'rebuild failed')


def _seat_mates(assembly, name: str) -> tuple:
    return tuple(f'{name}_{kind}' for kind in SEAT_MATES)


def _seated_on(assembly, name: str, host: str) -> str:
    """The instance the new fastener's seat mate lands on, if not the host."""
    for mate in list(getattr(assembly, 'mates', ()) or ()):
        if getattr(mate, 'name', '') != f'{name}_seated':
            continue
        for entity in (mate.entity_a, mate.entity_b):
            other = getattr(getattr(entity, 'instance', None), 'name', '')
            if other and other not in (name, host):
                return str(other)
    return ''


def did_not_settle(solve, name: str) -> bool:
    if solve is None or not getattr(solve, 'converged', False):
        return True
    residuals = getattr(solve, 'residuals', None) or {}
    for mate in _seat_mates(None, name):
        if mate not in residuals:
            return True
        try:
            if abs(float(residuals[mate])) > RESIDUAL_LIMIT:
                return True
        except (TypeError, ValueError):
            return True
    return False


def preflight_insert_fastener(assembly, spec: InsertFastenerSpec) -> tuple:
    """``(refusal, name, below)`` from the real call on a deepcopy.

    ``name`` is the instance name the kernel gives the fastener and
    ``below`` the fastener it stacks on ('' when it seats in the hole).
    Pure Python; no OpenCASCADE.
    """
    if assembly is None or spec is None:
        return NEED_RUN, '', ''
    try:
        clone = copy.deepcopy(assembly)
        host = clone.get_instance(spec.instance)
        kwargs = {'size': spec.size, 'hole': (host, spec.hole)}
        if spec.length is not None:
            kwargs['length'] = spec.length
        if spec.name:
            kwargs['name'] = spec.name
        inst = clone.insert_fastener(spec.standard, **kwargs)
        from kenforma.assembly.solver import solve_assembly
        solve = solve_assembly(clone)
    except Exception as exc:
        return plain_copy(format_exception(exc)), '', ''
    name = str(getattr(inst, 'name', '') or spec.name)
    if did_not_settle(solve, name):
        return NOT_SETTLED.format(name=name, inst=spec.instance,
                                  hole=spec.hole), name, ''
    return '', name, _seated_on(clone, name, spec.instance)


def ready_note(spec: InsertFastenerSpec, name: str, below: str = '') -> str:
    on = ON_TOP.format(below=below) if below else ''
    if spec.length is None:
        return READY_WASHER.format(
            std=_std_words(spec.standard), size=spec.size, name=name,
            inst=spec.instance, hole=spec.hole, on=on)
    return READY_SCREW.format(
        std=_std_words(spec.standard), size=spec.size,
        length=_mm(spec.length), name=name, inst=spec.instance,
        hole=spec.hole, on=on)


# -- emit ------------------------------------------------------------------

def _length_literal(value: float) -> str:
    number = float(value)
    return str(int(number)) if number == int(number) else repr(number)


def format_insert_fastener_call(spec: InsertFastenerSpec, variable: str, *,
                                host: str = HOST_FALLBACK) -> str:
    args = [repr(spec.standard), f'size={spec.size!r}']
    if spec.length is not None:
        args.append(f'length={_length_literal(spec.length)}')
    args.append(f'hole=({variable}, {spec.hole!r})')
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{host}.insert_fastener(' + ', '.join(args) + ')'


def plan_insert_fastener(source: str, spec: InsertFastenerSpec):
    """Append ``host.insert_fastener`` after the last top-level statement."""
    if spec is None:
        return Refusal(NEED_HOLE)
    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return tree
    from kenforma.ui.mate_emit import instance_variables
    variable = instance_variables(tree).get(spec.instance)
    if not variable:
        return Refusal(NO_HOLE)
    host = _assembly_name(tree) or HOST_FALLBACK
    call = format_insert_fastener_call(spec, variable, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=body + call + '\n',
        call_line=call_line,
        summary=ADDED_LINE.format(call=call, lineno=call_line),
        base=source,
    )


def _fail(window, message: str) -> Refusal:
    refused = Refusal(message)
    _show_window_error(window, refused)
    return refused


def _verified_solve(result):
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        solve = getattr(getattr(result, 'assembly', None), '_last_solve', None)
    return solve


def apply_insert_fastener_to_window(window, spec: InsertFastenerSpec):
    """One write, rebuild, then a cache-off verify re-run; roll back on error."""
    if not window_is_assembly(window):
        return _fail(window, ASSEMBLY_ONLY)
    if spec is None:
        return _fail(window, NEED_HOLE)
    source = current_source(window)
    refusal, name, _below = preflight_insert_fastener(
        current_assembly(window), spec)
    if refusal:
        return _fail(window, refusal)
    edit = plan_insert_fastener(source, spec)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    if not _write_edit(window, source, edit):
        return _fail(window, NOT_WRITTEN.format(
            error='the editor rejected the write'))
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(
            window, source, edit, prior_dirty,
            UNCHANGED.format(error=str(outcome.message or 'rebuild failed')
                             .strip().rstrip('.')),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=False)
    except Exception as exc:
        return _roll_back(window, source, edit, prior_dirty, UNCHANGED.format(
            error=format_exception(exc).rstrip('.')))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(window, source, edit, prior_dirty,
                          UNCHANGED.format(error=error.rstrip('.')))
    if did_not_settle(_verified_solve(verified), name):
        return _roll_back(window, source, edit, prior_dirty,
                          NOT_SETTLED_AFTER.format(
                              name=name, inst=spec.instance, hole=spec.hole))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_insert_fastener(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_insert_fastener_dialog import (
            open_insert_fastener_dialog,
        )
        return open_insert_fastener_dialog(window)
    return _run


__all__ = (
    'ASSEMBLY_ONLY', 'BAD_NAME', 'HOST_FALLBACK', 'INSERT_FASTENER_KEYWORDS',
    'InsertFastenerSpec', 'KEY_INSERT_FASTENER', 'NAME_TAKEN', 'NEED_HOLE',
    'NEED_RUN', 'NOT_SETTLED', 'NOT_SETTLED_AFTER', 'NOT_WRITTEN', 'NO_HOLE',
    'OK_TOOLTIP', 'STANDARD_TEXT', 'TITLE_INSERT_FASTENER', 'TOO_WIDE_HEAD',
    'TOO_WIDE_WASHER', 'UNCHANGED', 'apply_insert_fastener_to_window',
    'bind_insert_fastener', 'component_rows', 'default_length',
    'default_size', 'did_not_settle', 'format_insert_fastener_call',
    'grip_mm', 'hole_names', 'insert_fastener_command_enabled',
    'insert_fastener_disabled_reason', 'is_washer', 'lengths_for',
    'plain_copy', 'plan_insert_fastener', 'preflight_insert_fastener',
    'ready_note', 'seed_from_selection', 'sizes_for', 'standard_text',
    'standards', 'validate_insert_fastener',
)
