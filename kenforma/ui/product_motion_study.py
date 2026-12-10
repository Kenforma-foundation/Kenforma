"""
kenforma.ui.product_motion_study
================================
Ctrl+K Motion Study… — spec, validation, preview and emit.

No Qt. The dialog collects a :class:`MotionStudySpec`: one driving
distance or angle mate (seeded from the first ``window.selection`` pick
on one of its faces), a From and To value, a duration in seconds and a
study name. Validation builds the real
:class:`~kenforma.assembly.MotionStudy` against the live assembly, so a
non-driving mate or a bad time is refused in plain words. Preview poses
come from ``MotionStudy.sample(t)``; they are written to the instances
for display only and put back when the form closes. OK writes one
``asm.motion_study(...)`` line (plus ``MotionKey`` and unit imports
once) through the editor undo path; a failed rebuild rolls it back.
Studies are runtime-only (not in ``Assembly.to_dict``).

Saved studies (l39_667) are read back from the source: a study line in
the shape this form writes (one mate, a key at 0 s and one at the end)
reopens for edit, and OK replaces that line in place (one undo step);
any other study line plays and exports but is not edited. Export writes
one PNG per frame from the viewport when it can render, else the
``MotionStudy.export_frames`` pose files.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source, window_is_assembly,
)
from kenforma.ui.product_pipe_run import file_unit, parse_number, unit_label
from kenforma.ui.product_symmetric_mate import (
    _roll_back, _show_window_error, _show_window_ok, _write_edit,
    current_assembly,
)

KEY_MOTION_STUDY = 'motion_study'
TITLE_MOTION_STUDY = 'Motion Study\u2026'
# No 'animate' / 'explode': Exploded Views owns those queries.
MOTION_STUDY_KEYWORDS = ('motion study', 'keyframe', 'timeline', 'stroke')

PART_REFUSAL = 'Open an assembly document first.'
NEED_RUN = 'Run the assembly (F5) so its mates are known.'
NEED_DRIVING = ('Add a distance or angle mate first. A motion study '
                'drives one of those.')
NEED_MATE = 'Pick the mate to drive.'
NOT_DRIVING = ("'{name}' is not a distance or angle mate, so a motion "
               "study cannot drive it.")
NEED_NAME = 'Type a name for the study.'
NAME_TAKEN = "A motion study is already named '{name}'. Use another name."
BAD_VALUE = '{field} must be a number in {unit}.'
BAD_DURATION = 'Duration must be a number of seconds greater than 0.'
NO_SOLVE = ("The mates do not solve at {at} {unit}. Change the From or "
            "To value.")
EXPLODE_ACTIVE = ('Collapse the exploded view to preview the motion. '
                  'OK still adds the study.')
UNCHANGED = 'The study was not added. The assembly file is unchanged.'
NO_ASSEMBLY = 'This file has no Assembly to add a motion study to.'
READY = ("Drives '{mate}' from {a} to {b} {unit} over {s} s. Press Play or "
         "drag Time to preview. OK adds the study (one undo step).")
ADDED = 'Added motion study {name!r} (line {line}).'
# -- saved studies, playback and export (l39_667) --
NEW_STUDY = 'New study'
NAME_IN_FILE = ("The file already has a study named '{name}'. Pick it "
                "under Study to change it, or use another name.")
READY_EDIT = ("Changes '{study}': drives '{mate}' from {a} to {b} {unit} "
              "over {s} s. OK replaces that study (one undo step).")
SAME_AS_SAVED = ("'{study}' drives '{mate}' from {a} to {b} {unit} over "
                 "{s} s. Change a value to edit it; OK closes without "
                 "changing the file.")
PLAY_ONLY = ("'{name}' has more keys or tracks than this form edits. "
             "Play, Time and Export still work; edit its line in the "
             "editor.")
NOT_RUN_YET = "Run the assembly (F5) to play '{name}'."
EDITING = 'Editing {name}'
UPDATED = 'Updated motion study {name!r} (line {line}).'
NOT_UPDATED = 'The study was not changed. The assembly file is unchanged.'
EXPORTED = 'Wrote {n} {kind} to {folder}.'
NOT_EXPORTED = ('Could not write the frames to {folder}. Choose another '
                'folder.')
EXPORT_FPS = 30
SPEEDS = (0.25, 0.5, 1.0, 2.0)
_UNIT_NAMES = frozenset(('mm', 'cm', 'm', 'meter', 'inch', 'um',
                         'micrometer', 'degree', 'deg'))


@dataclass(frozen=True)
class MotionStudySpec:
    """What Motion Study… will write."""

    name: str
    mate: str
    start: float
    end: float
    duration: float
    unit: str = 'mm'


# -- options and seed --------------------------------------------------------

def _is_driving(mate) -> bool:
    from kenforma.assembly import MateType
    return getattr(mate, 'kind', None) in (MateType.OFFSET, MateType.ANGLE)


def _mate(assembly, name):
    for mate in getattr(assembly, 'mates', ()) or ():
        if getattr(mate, 'name', '') == name:
            return mate
    return None


def driving_mates(assembly) -> tuple:
    """Named distance / angle mates, in declaration order."""
    return tuple(str(m.name) for m in (getattr(assembly, 'mates', ()) or ())
                 if getattr(m, 'name', '') and _is_driving(m))


def is_angle(assembly, name: str) -> bool:
    from kenforma.assembly import MateType
    return getattr(_mate(assembly, name), 'kind', None) == MateType.ANGLE


def value_unit(assembly, name: str, length: str) -> str:
    return 'degree' if is_angle(assembly, name) else (length or 'mm')


def _refs(mate):
    for attr in ('entity_a', 'entity_b'):
        ref = getattr(mate, attr, None)
        inst = getattr(getattr(ref, 'instance', None), 'name', None)
        if inst:
            yield str(inst), str(getattr(ref, 'name', '') or '')


def seed_mate_index(names, assembly, selection) -> int:
    """First listed mate on a picked ``(instance, face)``, else its instance.

    Picks are read oldest first; ``0`` when nothing matches, ``-1`` with
    no names.
    """
    names = tuple(names)
    if not names:
        return -1
    try:
        items = [i for i in list(selection or ())
                 if isinstance(i, (tuple, list)) and len(i) >= 2]
    except TypeError:
        items = []
    for exact in (True, False):
        for item in items:
            inst, face = str(item[0] or ''), str(item[1] or '')
            for index, name in enumerate(names):
                for r_inst, r_face in _refs(_mate(assembly, name)):
                    if r_inst == inst and (not exact or r_face == face):
                        return index
    return 0


def motion_study_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if not window_is_assembly(window):
        return PART_REFUSAL
    assembly = current_assembly(window)
    if assembly is None:
        return NEED_RUN
    if not driving_mates(assembly):
        return NEED_DRIVING
    return ''


def motion_study_command_enabled(window) -> bool:
    return motion_study_disabled_reason(window) == ''


def window_unit(window) -> str:
    return file_unit(window) if window is not None else 'mm'


# -- validation --------------------------------------------------------------

def _quantity(value: float, unit: str):
    from kenforma.units import Q_
    unit = {'m': 'meter', 'in': 'inch', 'um': 'micrometer'}.get(unit, unit)
    return Q_(float(value), unit)


def _keys(spec: MotionStudySpec, unit: str) -> tuple:
    from kenforma.assembly import MotionKey
    return (MotionKey(t=0.0, mate=spec.mate,
                      value=_quantity(spec.start, unit)),
            MotionKey(t=float(spec.duration), mate=spec.mate,
                      value=_quantity(spec.end, unit)))


def build_study(assembly, spec: MotionStudySpec):
    """A bound, unregistered :class:`MotionStudy` (raises on a bad spec)."""
    from kenforma.assembly import MotionStudy
    unit = value_unit(assembly, spec.mate, spec.unit)
    return MotionStudy(spec.name, float(spec.duration), _keys(spec, unit),
                       _assembly=assembly)


def validate_motion_study(*, name='', mate='', start='', end='',
                          duration='', unit='mm', assembly=None,
                          in_file=(), editing='') -> tuple:
    """``(spec, error)``; ``spec`` is ``None`` when OK must stay off.

    ``in_file`` names the studies already written in the source and
    ``editing`` the one being changed (its own name stays free).
    """
    mate = str(mate or '').strip()
    if not mate:
        return None, NEED_MATE
    found = _mate(assembly, mate)
    if found is None or not _is_driving(found):
        return None, NOT_DRIVING.format(name=mate)
    shown = unit_label(value_unit(assembly, mate, unit))
    values = []
    for field, text in (('From', start), ('To', end)):
        parsed = parse_number(text)
        if parsed is None:
            return None, BAD_VALUE.format(field=field, unit=shown)
        values.append(float(parsed) + 0.0)
    seconds = parse_number(duration)
    if seconds is None or seconds <= 0.0:
        return None, BAD_DURATION
    name = str(name or '').strip()
    if not name:
        return None, NEED_NAME
    if name != editing and name in tuple(in_file or ()):
        return None, NAME_IN_FILE.format(name=name)
    if name != editing and name in (
            getattr(assembly, '_motion_studies', None) or {}):
        return None, NAME_TAKEN.format(name=name)
    spec = MotionStudySpec(name, mate, values[0], values[1], float(seconds),
                           unit or 'mm')
    try:
        build_study(assembly, spec)
    except ValueError:
        return None, NOT_DRIVING.format(name=mate)
    return spec, ''


def _shown(v) -> str:
    return str(int(v)) if float(v).is_integer() else format(v, '.6g')


def ready_note(spec: MotionStudySpec, assembly, saved=None) -> str:
    """Ready copy; ``saved`` (a :class:`SavedStudy`) when editing one."""
    fields = dict(
        mate=spec.mate, a=_shown(spec.start), b=_shown(spec.end),
        unit=unit_label(value_unit(assembly, spec.mate, spec.unit)),
        s=_shown(spec.duration))
    if saved is None:
        return READY.format(**fields)
    if saved.spec == spec:
        return SAME_AS_SAVED.format(study=saved.name, **fields)
    return READY_EDIT.format(study=saved.name, **fields)


# -- saved studies (l39_667) ---------------------------------------------------

@dataclass(frozen=True)
class SavedStudy:
    """One ``<asm>.motion_study(...)`` statement in the source.

    ``spec`` is ``None`` when the line is not in the one-mate, two-key
    shape this form writes; such a study plays but is not edited.
    """

    name: str
    line: int
    end_line: int
    spec: MotionStudySpec | None = None


def _literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None


def _study_call(node, host):
    value = node.value if isinstance(node, (ast.Expr, ast.Assign)) else None
    if (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
            and value.func.attr == 'motion_study'
            and isinstance(value.func.value, ast.Name)
            and value.func.value.id == host and value.args
            and isinstance(_literal(value.args[0]), str)):
        return value
    return None


def _key_fields(node):
    """``(t, mate, number, unit name)`` of ``MotionKey(t=, mate=, value=n * u)``."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == 'MotionKey' and not node.args):
        return None
    kw = {k.arg: k.value for k in node.keywords}
    if set(kw) != {'t', 'mate', 'value'}:
        return None
    value = kw['value']
    if not (isinstance(value, ast.BinOp) and isinstance(value.op, ast.Mult)
            and isinstance(value.right, ast.Name)
            and value.right.id in _UNIT_NAMES):
        return None
    t, mate, number = (_literal(kw['t']), _literal(kw['mate']),
                       _literal(value.left))
    if not (isinstance(mate, str) and all(
            isinstance(x, (int, float)) and not isinstance(x, bool)
            for x in (t, number))):
        return None
    return float(t), mate, float(number), value.right.id


def _editable_spec(call, name, assembly, length_unit):
    from kenforma.ui._source_rewrite import canonical_unit_kind
    if len(call.args) != 3 or call.keywords:
        return None
    duration = _literal(call.args[1])
    keys = call.args[2]
    if (not isinstance(duration, (int, float)) or isinstance(duration, bool)
            or duration <= 0 or not isinstance(keys, ast.List)
            or len(keys.elts) != 2):
        return None
    got = [_key_fields(k) for k in keys.elts]
    if None in got:
        return None
    (t0, mate0, a, u0), (t1, mate1, b, u1) = got
    if mate0 != mate1 or t0 != 0.0 or t1 != float(duration) or u0 != u1:
        return None
    found = _mate(assembly, mate0)
    if found is None or not _is_driving(found):
        return None
    want = canonical_unit_kind(value_unit(assembly, mate0, length_unit))
    if canonical_unit_kind(u0) != want:
        return None
    return MotionStudySpec(name, mate0, a + 0.0, b + 0.0, float(duration),
                           length_unit or 'mm')


def saved_studies(source: str, assembly=None, length_unit: str = 'mm'
                  ) -> tuple:
    """Top-level study statements of the file's Assembly, in order."""
    from kenforma.ui.mate_emit import _assembly_name
    try:
        tree = ast.parse(source or '')
    except SyntaxError:
        return ()
    host = _assembly_name(tree)
    if host is None:
        return ()
    found = []
    for node in tree.body:
        call = _study_call(node, host)
        if call is None:
            continue
        name = _literal(call.args[0])
        if any(s.name == name for s in found):
            continue
        found.append(SavedStudy(
            name, node.lineno, node.end_lineno or node.lineno,
            _editable_spec(call, name, assembly, length_unit)))
    return tuple(found)


def seed_study_index(saved, assembly, selection) -> int:
    """Combo row to open on: ``0`` is New study, ``n`` is ``saved[n-1]``.

    A pick on a face of a mate that an editable study drives opens that
    study (picks oldest first, exact face before instance); with no
    such pick the newest saved study reopens, so reopening edits it.
    """
    saved = tuple(saved or ())
    if not saved:
        return 0
    drives = tuple(s.spec.mate if s.spec is not None else '' for s in saved)
    try:
        items = [i for i in list(selection or ())
                 if isinstance(i, (tuple, list)) and len(i) >= 2]
    except TypeError:
        items = []
    for exact in (True, False):
        for item in items:
            inst, face = str(item[0] or ''), str(item[1] or '')
            for index, mate in enumerate(drives):
                for r_inst, r_face in _refs(_mate(assembly, mate)):
                    if r_inst == inst and (not exact or r_face == face):
                        return index + 1
    return len(saved)


def runtime_study(assembly, name: str):
    """The study the last run registered under ``name``, or ``None``."""
    return (getattr(assembly, '_motion_studies', None) or {}).get(name)


def study_duration(study) -> float:
    return float(getattr(study, '_duration_s', 0.0) or 0.0)


def snap_time(t: float, duration: float, steps: int) -> float:
    """``t`` on the slider grid (cached frames are shared by step)."""
    if duration <= 0.0 or steps <= 0:
        return 0.0
    return duration * round(steps * min(duration, max(0.0, t)) / duration) / steps


def play_time(elapsed: float, duration: float, *, loop: bool) -> tuple:
    """``(t, finished)`` for study time ``elapsed`` seconds in."""
    if duration <= 0.0:
        return 0.0, True
    elapsed = max(0.0, float(elapsed))
    if loop:
        return (elapsed % duration if elapsed > duration else elapsed), False
    return min(duration, elapsed), elapsed >= duration


# -- preview -----------------------------------------------------------------

def explode_active(assembly) -> bool:
    return bool(getattr(assembly, '_active_explode', None)
                or getattr(assembly, '_explode_tween', None))


def snapshot_poses(assembly) -> dict:
    return {inst.name: np.array(inst.transform, dtype=np.float64, copy=True)
            for inst in getattr(assembly, 'instances', ())}


def repaint(window) -> int:
    """Ask the viewport (and its GL widget) to paint; returns calls made.

    Placements re-sync on ``_explode_generation`` inside paint
    (``KenformaGLViewport._upload_instance_gpu_state``), and nothing
    else schedules that paint, so the preview asks for it.
    """
    viewport = getattr(window, '_viewport', None)
    calls = 0
    for widget in (getattr(viewport, '_gl_widget', None), viewport):
        update = getattr(widget, 'update', None)
        if callable(update):
            update()
            calls += 1
    return calls


def put_poses(window, assembly, poses: dict) -> None:
    """Write display poses to the instances and repaint."""
    from kenforma.assembly.explode import _bump_explode_display
    for inst in getattr(assembly, 'instances', ()):
        pose = poses.get(inst.name)
        if pose is not None:
            inst.transform = np.array(pose, dtype=np.float64, copy=True)
    _bump_explode_display(assembly)
    repaint(window)


def show_frame(window, assembly, study, t: float) -> dict:
    """``study.sample(t)`` shown on the instances. Returns the poses."""
    poses = study.sample(float(t))
    put_poses(window, assembly, poses)
    return poses


def viewport_grabber(window):
    """A no-arg frame grab from the GL viewport, or ``None`` without GL."""
    gl = getattr(getattr(window, '_viewport', None), '_gl_widget', None)
    grab = getattr(gl, 'grabFramebuffer', None)
    return grab if callable(grab) else None


def export_folder(folder, name: str) -> Path:
    safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in name)
    return Path(folder) / (safe or 'study')


def clear_export_outputs(folder) -> None:
    """Delete this exporter's ``frame_*.png`` and pose ``frame_*.json`` only."""
    path = Path(folder)
    if not path.is_dir():
        return
    for child in path.iterdir():
        if (child.is_file() and child.name.startswith('frame_')
                and child.suffix in ('.png', '.json')):
            child.unlink()


def export_study(window, assembly, study, folder, *, fps=EXPORT_FPS,
                 grab=None) -> tuple:
    """Frames of ``study`` under ``folder/<name>``. ``(paths, note)``.

    With ``grab`` (the viewport's framebuffer grab) each frame is posed
    on the live instances, painted and saved as ``frame_NNNN.png``;
    authored poses come back afterwards. Without it the shipped
    ``MotionStudy.export_frames`` writes its pose files. Either way the
    frame count is ``duration * fps + 1``. A shorter re-export first
    deletes this exporter's own frames in that folder so stale files
    from a longer run do not remain.
    """
    out = export_folder(folder, str(study.name))
    try:
        clear_export_outputs(out)
        if grab is None:
            paths = list(study.export_frames(out, fps))
            kind = 'pose frames (.json)'
        else:
            from kenforma.assembly.motion import (
                _validated_export_fps, _validated_export_frame_count,
            )
            rate = _validated_export_fps(fps)
            count = _validated_export_frame_count(study_duration(study), rate)
            out.mkdir(parents=True, exist_ok=True)
            authored = snapshot_poses(assembly)
            paths = []
            try:
                for index in range(count):
                    show_frame(window, assembly, study,
                               min(study_duration(study), index / rate))
                    path = out / f'frame_{index:04d}.png'
                    if not grab().save(str(path)):
                        raise OSError(str(path))
                    paths.append(path)
            finally:
                put_poses(window, assembly, authored)
            kind = 'images (.png)'
    except (OSError, ValueError):
        return [], NOT_EXPORTED.format(folder=out)
    return paths, EXPORTED.format(n=len(paths), kind=kind, folder=out)


# -- source ------------------------------------------------------------------

def _number(value: float) -> str:
    return repr(float(value) + 0.0)


def _ensure_motion_key(source: str):
    tree = ast.parse(source)
    last = 0
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == (
                'kenforma.assembly') and any(
                a.name == 'MotionKey' and a.asname is None
                for a in node.names):
            return source
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            last = node.end_lineno or node.lineno
    lines = source.splitlines(keepends=True)
    lines.insert(last, 'from kenforma.assembly import MotionKey\n')
    return ''.join(lines)


def format_motion_study_call(host: str, spec: MotionStudySpec,
                             spelling: str) -> str:
    def key(t, v):
        return (f'MotionKey(t={_number(t)}, mate={spec.mate!r}, '
                f'value={_number(v)} * {spelling})')
    return (f'{host}.motion_study({spec.name!r}, {_number(spec.duration)}, '
            f'[{key(0.0, spec.start)}, {key(spec.duration, spec.end)}])')


def _replace_study(text: str, host: str, saved: SavedStudy, call: str):
    """``(text, line)`` with ``saved``'s statement swapped for ``call``."""
    tree = ast.parse(text)
    for node in tree.body:
        found = _study_call(node, host)
        if found is not None and _literal(found.args[0]) == saved.name:
            lines = text.splitlines(keepends=True)
            first, last = node.lineno - 1, (node.end_lineno or node.lineno)
            lines[first:last] = [call + '\n']
            return ''.join(lines), node.lineno
    return None


def apply_motion_study(source: str, spec: MotionStudySpec, *, assembly=None,
                       replace: SavedStudy | None = None):
    """The study line after the last statement, or a refusal.

    With ``replace`` the saved study's statement is rewritten in place.
    """
    from kenforma.ui._source_rewrite import ensure_unit_import
    from kenforma.ui.mate_emit import _assembly_name
    from kenforma.ui.sketch_emit import SourceEdit
    if spec is None:
        return Refusal(UNCHANGED)
    try:
        tree = ast.parse(source or '')
    except SyntaxError:
        return Refusal(UNCHANGED)
    host = _assembly_name(tree)
    if host is None:
        return Refusal(NO_ASSEMBLY)
    got = ensure_unit_import(
        source, value_unit(assembly, spec.mate, spec.unit))
    if isinstance(got, Refusal):
        return got
    text, spelling = got
    text = _ensure_motion_key(text)
    if replace is not None:
        swapped = _replace_study(
            text, host, replace, format_motion_study_call(host, spec, spelling))
        if swapped is None:
            return Refusal(NOT_UPDATED)
        new_text, call_line = swapped
        if new_text == source:
            return Refusal(NOT_UPDATED)
        return SourceEdit(text=new_text, call_line=call_line,
                          summary=UPDATED.format(name=spec.name,
                                                 line=call_line),
                          base=source)
    body = text if text.endswith('\n') else text + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=body + format_motion_study_call(host, spec, spelling) + '\n',
        call_line=call_line,
        summary=ADDED.format(name=spec.name, line=call_line),
        base=source,
    )


def apply_motion_study_to_window(window, spec: MotionStudySpec, *,
                                 replace: SavedStudy | None = None):
    """One write, rebuild; roll back on a failed rebuild."""
    from kenforma.ui.rebuild_after_edit import run_after_edit
    if not window_is_assembly(window):
        refused = Refusal(PART_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = apply_motion_study(source, spec, assembly=current_assembly(window),
                              replace=replace)
    unchanged = UNCHANGED if replace is None else NOT_UPDATED
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    if not _write_edit(window, source, edit):
        refused = Refusal(unchanged)
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(window, source, edit, prior_dirty, unchanged)
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_motion_study(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_motion_study_dialog import (
            open_motion_study_dialog,
        )
        open_motion_study_dialog(window)
    return _run
