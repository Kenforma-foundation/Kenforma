"""
kenforma.ui.product_sweep_3d_sketch
===================================
Ctrl+K Swept Boss Along 3D Sketch… — spec, validation, emit. No Qt.

Slice 2 of 3D sketching (slice 1 is Ctrl+K 3D Sketch…, #4667). It is
SolidWorks' Swept Boss/Base with a *Circular Profile*: pick a 3D sketch
as the path, type a diameter, and optionally a wall thickness for a
tube. It runs over shipped public API only: ``Part.plane_through_points``,
``Part.sketch`` with one circle, and ``Part.sweep(path_feature=...)``.

The path comes from the live ``window.selection`` (a picked 3D sketch)
or the newest 3D sketch on the last run. Plain checks run per
keystroke. The kernel check solves the path on a ``copy.deepcopy`` of
the last-run part and makes the same three calls OK writes. When
OpenCASCADE is importable it then evaluates that copy, so a
self-intersecting rod is refused with the same sentence as Sweep…
(``STATUS_SELF``) before OK is enabled. OK writes one block after the
3D sketch (one undo step): a datum plane square to the path at its
start point, a circle sketch on it, and the sweep. A later rebuild
error rolls the write back.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import keyword
import math
import re
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.geometry.sweep_path import (
    STATUS_FAR, STATUS_HOLE, STATUS_NO_VOLUME, STATUS_NOT_CLOSED, STATUS_SELF,
)
from kenforma.ui.product_pipe_run import _q, parse_number, si_per_unit, unit_label
from kenforma.ui.product_surface_extend import _show_window_error, window_unit

KEY_SWEEP_3D_SKETCH = 'sweep_3d_sketch'
TITLE_SWEEP_3D_SKETCH = 'Swept Boss Along 3D Sketch\u2026'
SWEEP_3D_SKETCH_KEYWORDS = (
    'circular profile', 'tube along path', 'wire along 3d sketch',
    'sweep along 3d sketch',
)
GROUP_SWEEP_3D_SKETCH = 'Features'
NAME_PREFIX = 'Sweep'
THIN_DIR = 'inside'

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so the part is known.'
NO_PATH = 'Add a 3D sketch first (Ctrl+K 3D Sketch\u2026), then run the file.'
NEED_NAME = 'Type a name for the sweep.'
NAME_TAKEN = "There is already a feature called '{name}'. Type another name."
NEED_PATH = 'Choose the 3D sketch to sweep along.'
DIAMETER_INVALID = 'Diameter must be a number more than 0 {unit}.'
WALL_INVALID = ('Wall must be a number more than 0 {unit}, or empty for a '
                'solid rod.')
WALL_TOO_THICK = ('A {wall} {unit} wall fills a {diameter} {unit} tube. '
                  'Make the wall less than {half} {unit}.')
PATH_BROKEN = ('{path} cannot be swept along: {why}')
UNCHANGED = 'The sweep was not added. The feature tree is unchanged.'
NO_PART = 'This file has no Part to add a sweep to.'
IGNORED = 'Ignored: {pick} (only a picked 3D sketch becomes the path).'
NOT_DRAWN = ('The 3D view cannot draw a sweep along a 3D sketch yet; the '
             'body is still built and exported.')
AT_START = ('The circle sits square to {path} at its first point. If that '
            'point moves later, make the sweep again.')

_KERNEL_PREFIX = re.compile(
    r"^(Part\.\w+(\([^)]*\))?|3D sketch) ?'?[^':]*'?\s*:\s*")


@dataclass(frozen=True)
class Sweep3DSketchSpec:
    """What OK writes. Lengths are in ``unit``; ``wall`` 0 is solid."""

    name: str
    path: str
    diameter: float
    wall: float = 0.0
    unit: str = 'mm'


# -- part reads ----------------------------------------------------------------

def sketch_3d_names(part) -> tuple:
    """3D sketch feature names on the last run, in tree order."""
    names = []
    for node in getattr(part, '_features', None) or ():
        if getattr(node, 'kind', '') == 'sketch_3d' and getattr(
                node, 'name', None):
            names.append(str(node.name))
    return tuple(dict.fromkeys(names))


def _sketch_3d_object(part, name: str):
    for node in getattr(part, '_features', None) or ():
        if getattr(node, 'kind', '') == 'sketch_3d' and str(
                getattr(node, 'name', '')) == name:
            return (getattr(node, 'params', None) or {}).get('sketch')
    return None


# -- palette -------------------------------------------------------------------

def sweep_3d_sketch_disabled_reason(window) -> str:
    if window is not None and window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return NEED_RUN
    if not sketch_3d_names(part):
        return NO_PATH
    return ''


def sweep_3d_sketch_command_enabled(window) -> bool:
    return sweep_3d_sketch_disabled_reason(window) == ''


# -- names / seeds -------------------------------------------------------------

def taken_names(part, source: str = '') -> frozenset:
    """Feature names on the last run, plus every ``name='...'`` literal
    in ``source`` (calls that have not run yet)."""
    names = set()
    for node in getattr(part, '_features', None) or ():
        if getattr(node, 'name', None):
            names.add(str(node.name))
    try:
        tree = ast.parse(source or '')
    except SyntaxError:
        tree = None
    for node in ast.walk(tree) if tree is not None else ():
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if (kw.arg == 'name' and isinstance(kw.value, ast.Constant)
                        and isinstance(kw.value.value, str)):
                    names.add(kw.value.value)
    return frozenset(names)


def helper_names(name: str) -> tuple:
    """The plane and profile names OK writes next to sweep ``name``."""
    return (f'{name}Plane', f'{name}Profile')


def next_name(part, source: str = '') -> str:
    """``Sweep<n>``: the first free one whose helpers are free too."""
    taken = taken_names(part, source)
    n = 1
    while True:
        name = f'{NAME_PREFIX}{n}'
        if name not in taken and not set(helper_names(name)) & taken:
            return name
        n += 1


def seed_path(window) -> tuple:
    """``(path, ignored)``: the last picked 3D sketch in the real
    ``window.selection`` (a pick inside it counts), else the newest 3D
    sketch; every other pick is ignored."""
    from kenforma.ui.product_vent import selected_face_identifiers

    names = sketch_3d_names(getattr(window, '_last_part', None))
    picked, ignored = '', []
    for ident in selected_face_identifiers(window):
        hit = next((n for n in names
                    if ident == n or ident.startswith(n + '.')), '')
        if hit:
            picked = hit
        else:
            ignored.append(ident)
    return picked or (names[-1] if names else ''), tuple(ignored)


# -- validation ----------------------------------------------------------------

def _shown(value: float) -> str:
    text = f'{float(value):.6g}'
    return '0' if text == '-0' else text


def validate_sweep_3d_sketch(name: str, path: str, diameter, wall='',
                             unit: str = 'mm', taken=frozenset(),
                             paths=()) -> tuple:
    """``(spec, error)`` with no kernel call; first wrong field speaks."""
    name = str(name or '').strip()
    label = unit_label(unit)
    if not name:
        return None, NEED_NAME
    for candidate in (name,) + helper_names(name):
        if candidate in taken:
            return None, NAME_TAKEN.format(name=candidate)
    path = str(path or '').strip()
    if not path or (paths and path not in paths):
        return None, NEED_PATH
    dia = parse_number(diameter)
    if dia is None or dia <= 0.0:
        return None, DIAMETER_INVALID.format(unit=label)
    wall_text = str(wall or '').strip()
    thick = 0.0
    if wall_text:
        thick = parse_number(wall_text)
        if thick is None or thick <= 0.0:
            return None, WALL_INVALID.format(unit=label)
        if thick >= dia / 2.0:
            return None, WALL_TOO_THICK.format(
                wall=_shown(thick), diameter=_shown(dia),
                half=_shown(dia / 2.0), unit=label)
    return Sweep3DSketchSpec(name, path, dia, thick, unit or 'mm'), ''


def plain_copy(exc) -> str:
    """Kernel text in plain words: no API names or exception classes."""
    text = '' if exc is None else str(exc).strip()
    text = re.sub(r'^\w+(Error|Exception):\s*', '', text)
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    for api in ('Part.sweep', 'Part.plane_through_points', 'Part.sketch_3d',
                'path_feature', 'sk3.'):
        text = text.replace(api, 'the sweep' if api == 'Part.sweep' else '')
    text = re.sub(r'\s+', ' ', text).strip(' .:')
    return (text[:1].upper() + text[1:] + '.') if text else ''


#: Kernel sweep-path refusals (``Sketch3D.path_points_si``) in plain words.
PATH_WHY = (
    ('not converged', 'its locks cannot all hold at once.'),
    ('disconnected', 'its lines do not join up into one chain.'),
    ('branches', 'it branches. Make it one chain of lines.'),
    ('mixes lines and splines', 'it mixes lines and a spline. Keep one kind.'),
    ('splines; a sweep path', 'it has more than one spline. Keep one.'),
    ('no line or spline', 'it has no line or spline yet.'),
    ('zero-length', 'two points in a row are in the same place.'),
)


def path_why(exc) -> str:
    """Why a 3D sketch is no sweep path, lower-case, plain words."""
    text = '' if exc is None else str(exc)
    for needle, why in PATH_WHY:
        if needle in text:
            return why
    why = plain_copy(exc) or UNCHANGED
    why = re.sub(r"^3D sketch '[^']*'\s*", '', why)
    return why[:1].lower() + why[1:]


def _build_why(exc) -> str:
    """OCC / FeatureBuildError text in the same sentences Sweep… uses."""
    try:
        from kenforma.export.step import (
            SweepNoVolume, SweepProfileFarFromPath, SweepProfileHasHole,
            SweepProfileNotClosed, SweepSelfIntersection,
        )
    except ImportError:
        return plain_copy(exc) or UNCHANGED
    mapping = (
        (SweepProfileNotClosed, STATUS_NOT_CLOSED),
        (SweepProfileFarFromPath, STATUS_FAR),
        (SweepSelfIntersection, STATUS_SELF),
        (SweepProfileHasHole, STATUS_HOLE),
        (SweepNoVolume, STATUS_NO_VOLUME),
    )
    for cls, sentence in mapping:
        if isinstance(exc, cls):
            return sentence
    return plain_copy(exc) or UNCHANGED


# -- geometry ------------------------------------------------------------------

def _unit_vector(v):
    n = math.sqrt(sum(c * c for c in v))
    return tuple(c / n for c in v)


def start_frame(points_si) -> tuple:
    """``(origin, radial, second)`` in metres: the path start and two
    unit vectors spanning the plane square to the first segment."""
    origin = tuple(float(c) for c in points_si[0])
    tangent = _unit_vector(tuple(
        float(b) - float(a) for a, b in zip(points_si[0], points_si[1])))
    hint = (1.0, 0.0, 0.0) if abs(tangent[0]) < 0.9 else (0.0, 1.0, 0.0)
    dot = sum(h * t for h, t in zip(hint, tangent))
    radial = _unit_vector(tuple(h - dot * t for h, t in zip(hint, tangent)))
    second = (tangent[1] * radial[2] - tangent[2] * radial[1],
              tangent[2] * radial[0] - tangent[0] * radial[2],
              tangent[0] * radial[1] - tangent[1] * radial[0])
    return origin, radial, second


def path_points(part, path: str) -> tuple:
    """Solved world-SI path points (does not mutate ``part``)."""
    sk3 = _sketch_3d_object(part, path)
    if sk3 is None:
        raise ValueError(NEED_PATH)
    return sk3.path_points_si()


def frame_points(points_si, unit: str) -> tuple:
    """Three plane points in ``unit``: start, start + radial, start +
    second (one unit along each)."""
    per = si_per_unit(unit or 'mm')
    origin, radial, second = start_frame(points_si)
    o = tuple(c / per for c in origin)
    return (o, tuple(o[i] + radial[i] for i in range(3)),
            tuple(o[i] + second[i] for i in range(3)))


def path_length(points_si) -> float:
    return sum(math.dist(a, b) for a, b in zip(points_si, points_si[1:]))


def _quantity(unit: str):
    from kenforma.units import Q_
    name = {'m': 'meter', 'in': 'inch', 'um': 'micrometer'}.get(
        unit, unit or 'mm')
    return lambda v: Q_(float(v), name)


def build_on(part, spec: Sweep3DSketchSpec, points_si=None):
    """The real API calls OK's block makes, on ``part``. Returns the
    sweep's FeatureNode."""
    q = _quantity(spec.unit)
    pts = points_si if points_si is not None else path_points(part, spec.path)
    plane_name, profile_name = helper_names(spec.name)
    p1, p2, p3 = (tuple(q(c) for c in p) for p in frame_points(pts, spec.unit))
    plane = part.plane_through_points(p1, p2, p3, name=plane_name)
    radius = q(spec.diameter / 2.0)

    def profile(sk):
        centre = sk.point(q(0), q(0), name='O')
        sk.circle(centre, radius=radius, name='outer')
        sk.constrain(sk.fixed_point(centre))
        return sk

    sketch = part.sketch(plane, name=profile_name)(profile)
    extra = {}
    if spec.wall:
        extra = dict(thin=q(spec.wall), thin_dir=THIN_DIR)
    return part.sweep(sketch, path_feature=spec.path, name=spec.name, **extra)


def preflight_sweep_3d_sketch(part, spec) -> str:
    """'' when the path solves, the copy records the same three calls,
    and (when OpenCASCADE is importable) that copy builds."""
    if spec is None:
        return UNCHANGED
    if part is None:
        return NEED_RUN
    host = copy.deepcopy(part)
    try:
        pts = path_points(host, spec.path)
    except Exception as exc:
        return PATH_BROKEN.format(path=spec.path, why=path_why(exc))
    try:
        build_on(host, spec, pts)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED
    why = _occ_preflight(host)
    if why and why not in _BUILD_SENTENCES:
        if spec.wall and preflight_sweep_3d_sketch(
                part, dataclasses.replace(spec, wall=0.0)) == STATUS_SELF:
            return STATUS_SELF
        if _OCC_NOISE.search(why):
            return UNCHANGED
    return why


#: OCC internals that must never reach the note (BRepAlgoAPI, Message_Report).
_OCC_NOISE = re.compile(r'BRep\w*|Message_\w+|className|Standard_\w+')
_BUILD_SENTENCES = (STATUS_NOT_CLOSED, STATUS_FAR, STATUS_SELF, STATUS_HOLE,
                    STATUS_NO_VOLUME)


def _occ_preflight(part) -> str:
    """'' when OCC is missing or the copy builds; else a plain refusal."""
    try:
        import OCC.Core  # noqa: F401
    except ImportError:
        return ''
    try:
        from kenforma.export.step import (
            ExportUnavailableError, FeatureBuildError, FeatureEvaluator,
        )
    except ImportError:
        return ''
    try:
        FeatureEvaluator(part, posed=False).evaluate(use_cache=False)
    except ExportUnavailableError:
        return ''
    except FeatureBuildError as exc:
        return _build_why(exc)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED
    return ''


def readback(spec, part=None) -> str:
    label = unit_label(spec.unit)
    body = (f'a tube with a {_shown(spec.wall)} {label} wall' if spec.wall
            else 'a solid rod')
    length = ''
    try:
        pts = path_points(part, spec.path) if part is not None else None
    except Exception:
        pts = None
    if pts:
        per = si_per_unit(spec.unit or 'mm')
        length = f' ({_shown(path_length(pts) / per)} {label} long)'
    return (f'{spec.name}: a {_shown(spec.diameter)} {label} circle swept '
            f'along {spec.path}{length}, {body}.')


# -- emit ----------------------------------------------------------------------

def variable_for(name: str, source: str = '', suffix: str = '') -> str:
    """A fresh Python name: ``Sweep1`` + ``_plane`` → ``sweep1_plane``."""
    from kenforma.ui.sketch_emit import _fresh_ident, _parse
    from kenforma.ui.view_drag import _module_bindings
    base = re.sub(r'\W+', '_', str(name or '').strip().lower()).strip('_')
    if not base or base[0].isdigit():
        base = 'sweep_' + base if base else 'sweep'
    base += suffix
    tree = _parse(source or '')
    used = set() if isinstance(tree, Refusal) else _module_bindings(tree)
    used.update(keyword.kwlist)
    return _fresh_ident(used, base)


def format_sweep_3d_sketch_block(owner: str, spec: Sweep3DSketchSpec,
                                 points_si, source: str = '') -> list:
    """The source lines OK writes, in order."""
    unit = spec.unit or 'mm'
    plane_name, profile_name = helper_names(spec.name)
    plane_var = variable_for(spec.name, source, '_plane')
    profile_var = variable_for(spec.name, source + f'\n{plane_var} = 0\n',
                               '_profile')

    def point(p):
        return '(' + ', '.join(_q(round(c, 9) + 0.0, unit, source)
                               for c in p) + ')'

    p1, p2, p3 = frame_points(points_si, unit)
    radius = _q(spec.diameter / 2.0, unit, source)
    zero = _q(0.0, unit, source)
    sweep_args = [profile_var, f'path_feature={spec.path!r}',
                  f'name={spec.name!r}']
    if spec.wall:
        sweep_args += [f'thin={_q(spec.wall, unit, source)}',
                       f'thin_dir={THIN_DIR!r}']
    return [
        f'{plane_var} = {owner}.plane_through_points(',
        f'    {point(p1)},',
        f'    {point(p2)},',
        f'    {point(p3)},',
        f'    name={plane_name!r})',
        '',
        '',
        f'@{owner}.sketch({plane_var}, name={profile_name!r})',
        f'def {profile_var}(sk):',
        f"    centre = sk.point({zero}, {zero}, name='O')",
        f"    sk.circle(centre, radius={radius}, name='outer')",
        '    sk.constrain(sk.fixed_point(centre))',
        '    return sk',
        '',
        '',
    ] + _call_lines(f'{owner}.sweep(', sweep_args)


def _call_lines(head: str, args) -> list:
    """``head(args)`` on one line when it fits 79 columns, else one
    argument per line."""
    one = f'{head}{", ".join(args)})'
    if len(one) <= 79:
        return [one]
    return [head] + [f'    {a},' for a in args[:-1]] + [f'    {args[-1]})']


def apply_sweep_3d_sketch(source: str, spec, *, part=None, check: bool = True):
    """One block after the part's last statement, or a refusal."""
    from kenforma.ui.product_sketch_3d import insert_after
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_length_unit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if part is None:
        return Refusal(NEED_RUN, UNCHANGED)
    if check:
        refusal = preflight_sweep_3d_sketch(part, spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
    try:
        points_si = path_points(copy.deepcopy(part), spec.path)
    except Exception as exc:
        return Refusal(plain_copy(exc) or UNCHANGED, UNCHANGED)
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
    block = format_sweep_3d_sketch_block(owner, spec, points_si, text)
    if after < len(lines) or (lines and lines[after - 1].strip()):
        block = ['', ''] + block
    lines[after:after] = block
    head = f'{owner}.sweep('
    call_line = after + 1 + next(
        i for i, line in enumerate(block) if line.startswith(head))
    return SourceEdit(text=_join(text, lines), call_line=call_line,
                      summary=f'Sweep {spec.name}', base=source)


def apply_sweep_3d_sketch_to_window(window, spec, *, check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = apply_sweep_3d_sketch(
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


def bind_sweep_3d_sketch(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_sweep_3d_sketch_dialog import (
            open_sweep_3d_sketch_dialog,
        )
        open_sweep_3d_sketch_dialog(window)
    return _run


__all__ = (
    'AT_START', 'ASSEMBLY_REFUSAL', 'DIAMETER_INVALID',
    'GROUP_SWEEP_3D_SKETCH', 'IGNORED', 'KEY_SWEEP_3D_SKETCH', 'NAME_TAKEN',
    'NEED_NAME', 'NOT_DRAWN', 'NEED_PATH', 'NEED_RUN', 'NO_PART', 'NO_PATH',
    'PATH_BROKEN', 'STATUS_SELF', 'SWEEP_3D_SKETCH_KEYWORDS',
    'Sweep3DSketchSpec',
    'THIN_DIR', 'TITLE_SWEEP_3D_SKETCH', 'UNCHANGED', 'WALL_INVALID',
    'WALL_TOO_THICK', 'apply_sweep_3d_sketch',
    'apply_sweep_3d_sketch_to_window', 'bind_sweep_3d_sketch', 'build_on',
    'format_sweep_3d_sketch_block', 'frame_points', 'helper_names',
    'next_name', 'path_length', 'path_points', 'path_why', 'plain_copy',
    'preflight_sweep_3d_sketch', 'readback', 'seed_path', 'sketch_3d_names',
    'start_frame', 'sweep_3d_sketch_command_enabled',
    'sweep_3d_sketch_disabled_reason', 'taken_names',
    'validate_sweep_3d_sketch', 'variable_for', 'window_unit',
)
