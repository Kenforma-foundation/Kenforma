"""
kenforma.ui.sketch_normal_to
============================
Sketch-entry camera and visibility (#2920).

On enter, the camera looks at the sketch plane from its +normal side
in a right-handed frame (never mirrored). Other planes, datums and
the axis triad hide; other sketches dim; solids ghost. The pre-entry
camera and visibility are snapshotted and restored on Exit (Enter)
or cancel (Esc). Nothing is pushed on the undo stack.

Auto Normal To (QSettings ``autoNormalTo``, default ON) is the
entry look. Off still hides other planes; View ▸ Normal To still
orients on demand. Exit restores the pre-entry camera only when
Auto Normal To moved it and the user has not orbited, panned or
zoomed since entry. When Auto is off and the live pose is still
the entry pose, a solid that latched fitted while sitting still
gets the same orientation-preserving refit (GPU N1 / #3196).
An assembly also checks that ``scene_bounds`` is a non-empty
finite box before that fit; invalid bounds stay restore-only.
That Exit fit then uses the live widget aspect so a tall
viewport (editor pane open) still frames the solid (#3284).
Plane visibility always restores. After Exit, an unconsumed
sketch stays drawn in the normal sketch colour and stays
pickable (#3390). A sketch a later feature consumed stays
hidden. A user-set eye hide or show wins over that default.
Uncalled plane sketches are listed in the feature tree with
an eye (#3416). View ▸ Sketches is one checkable toggle
(Show All / Hide All). Fit includes them. Show All does not
write overrides for a sketch a later feature consumed —
those stay hidden. The eye persists with the document, so
its tooltip must not say session-only. Exit fits when the
edited sketch would leave the viewport; an already-visible
sketch keeps the view. Origin pick and Fit use
``sketch.is_origin``, not a name match.
No public Python API. The window drives this module. Normal
To is Ctrl+Shift+8. Ctrl+8 stays Open Recent (Ctrl+1…Ctrl+9).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from kenforma.ui.safe_camera import CameraPose, read_pose, write_pose


#: UX spec: the entry look lasts 300 ms.
ENTRY_ANIM_MS = 300

#: QSettings key. Camel-case, like ``axisTriadVisible``. Default ON.
AUTO_NORMAL_TO_SETTING = 'autoNormalTo'

#: View menu caption. The ampersand is the mnemonic.
AUTO_NORMAL_TO_MENU_LABEL = '&Auto Normal To'

#: Ctrl+1…Ctrl+9 is Open Recent. Do not steal Ctrl+8.
CHORD_NORMAL_TO_CANDIDATE = 'Ctrl+8'

#: View ▸ Sketches. One checkable toggle (#3416 item 2).
SKETCHES_MENU_LABEL = 'Sketches'
SKETCHES_SHOW_ALL_LABEL = SKETCHES_MENU_LABEL
SKETCHES_HIDE_ALL_LABEL = SKETCHES_MENU_LABEL

#: Degenerate AABB — same floor as ``KenformaGLViewport.MIN_FITTABLE_SPAN_M``.
MIN_FITTABLE_SPAN_M = 1e-5


@dataclass
class IdleSketchRow:
    """Uncalled ``@part.sketch`` listed in the feature tree (#3416)."""

    name: str
    ident: tuple
    visible: bool
    sketch: object = None
    frame: object = None
    kind: str = 'idle_sketch'


def coerce_auto_normal_to(value, default: bool = True) -> bool:
    """QSettings may hand back a bool, 0/1, or the ini strings.

    ``bool('false')`` is True, so a closed option would come back on
    the next launch if the string were cast directly.
    """
    if value is None:
        return bool(default)
    if isinstance(value, str):
        return value.strip().lower() not in ('false', '0', '')
    return bool(value)


def auto_normal_to_enabled(window=None) -> bool:
    """True when sketch entry should look normal to the plane."""
    getter = getattr(window, '_settings', None) if window is not None else None
    raw = True
    if callable(getter):
        try:
            raw = getter().value(AUTO_NORMAL_TO_SETTING, True)
        except (AttributeError, RuntimeError, TypeError):
            raw = True
    return coerce_auto_normal_to(raw, default=True)


def entry_plane_visibility(plane_names, placed) -> dict:
    """Which named planes stay visible while sitting on ``placed``.

    The sitting plane stays on; every other origin plane and datum
    hides. Qt-free: the window applies this map through the overlay.
    """
    sitting = _sitting_plane_name(placed)
    return {str(name): str(name) == sitting for name in plane_names}


def ctrl_8_is_free() -> bool:
    """False: Open Recent already owns Ctrl+1…Ctrl+9, including Ctrl+8."""
    from kenforma.ui.primary_chrome import CHORD_RECENT, HELP_CHORDS

    if 'Ctrl+8' in (CHORD_RECENT or '') or 'Ctrl+1' in (CHORD_RECENT or ''):
        return False
    return all(row.chord != CHORD_NORMAL_TO_CANDIDATE for row in HELP_CHORDS)


def _as_vec(value) -> Optional[tuple[float, float, float]]:
    try:
        xyz = (float(value[0]), float(value[1]), float(value[2]))
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(c) for c in xyz):
        return None
    return xyz


def _length(vec) -> float:
    return math.sqrt(vec[0] * vec[0] + vec[1] * vec[1] + vec[2] * vec[2])


def _unit(vec) -> Optional[tuple[float, float, float]]:
    parsed = _as_vec(vec)
    if parsed is None:
        return None
    length = _length(parsed)
    if length < 1e-12:
        return None
    return (parsed[0] / length, parsed[1] / length, parsed[2] / length)


def _cross(a, b) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def right_handed_basis(frame):
    """``(u, v, n)`` with ``n = ax_x × ax_y`` and ``u × v == n``.

    The kernel's XZ table stores a left-handed ``normal``. The camera
    derives ``n`` from the UV axes so the picture is not mirrored.
    """
    ax_x = _unit(getattr(frame, 'ax_x', None))
    ax_y = _unit(getattr(frame, 'ax_y', None))
    if ax_x is not None and ax_y is not None:
        derived = _unit(_cross(ax_x, ax_y))
        if derived is not None:
            vertical = _unit(_cross(derived, ax_x))
            if vertical is not None:
                horizontal = _unit(_cross(vertical, derived))
                if horizontal is not None:
                    return horizontal, vertical, derived
    normal = _unit(getattr(frame, 'normal', None))
    if normal is None:
        return None
    if ax_x is not None:
        vertical = _unit(_cross(normal, ax_x))
        if vertical is not None:
            horizontal = _unit(_cross(vertical, normal))
            if horizontal is not None:
                return horizontal, vertical, normal
    if ax_y is not None:
        horizontal = _unit(_cross(ax_y, normal))
        if horizontal is not None:
            vertical = _unit(_cross(normal, horizontal))
            if vertical is not None:
                return horizontal, vertical, normal
    hint = (0.0, 0.0, 1.0) if abs(normal[2]) < 0.9 else (1.0, 0.0, 0.0)
    horizontal = _unit(_cross(hint, normal))
    if horizontal is None:
        return None
    vertical = _unit(_cross(normal, horizontal))
    if vertical is None:
        return None
    return horizontal, vertical, normal


def look_pose_for_plane(frame, *, distance: float,
                        target=None) -> Optional[CameraPose]:
    """Orbit pose that looks from the +normal side, right-handed.

    ``view_direction`` is ``−normal``: the eye sits on the +normal
    side. ``up`` is the rebuilt ``v``. Distance is kept; the target
    defaults to the plane origin.
    """
    basis = right_handed_basis(frame)
    if basis is None:
        return None
    _u, vertical, normal = basis
    look = (-normal[0], -normal[1], -normal[2])
    from kenforma.ui.viewcube import azimuth_elevation

    # Exact ±90° on ±Z. view_up carries the UV vertical so the
    # pole is a right-handed basis, not a 89.9° snap_elevation.
    azimuth, elevation = azimuth_elevation(look)
    if abs(look[0]) < 1e-12 and abs(look[1]) < 1e-12:
        elevation = 90.0 if look[2] < 0.0 else -90.0
        azimuth = 0.0
    origin = _as_vec(target)
    if origin is None:
        origin = _as_vec(getattr(frame, 'origin', None)) or (0.0, 0.0, 0.0)
    dist = float(distance) if math.isfinite(float(distance)) else 0.35
    if dist <= 0.0:
        dist = 0.35
    return CameraPose(
        azimuth=float(azimuth),
        elevation=float(elevation),
        distance=dist,
        target=origin,
        up=vertical,
    )


def camera_direction(camera) -> Optional[tuple[float, float, float]]:
    """Unit vector from the target toward the eye (the +normal look)."""
    if camera is None:
        return None
    try:
        eye = camera.position()
        target = getattr(camera, 'target')
        return _unit((
            float(eye[0]) - float(target[0]),
            float(eye[1]) - float(target[1]),
            float(eye[2]) - float(target[2]),
        ))
    except (AttributeError, TypeError, ValueError, IndexError):
        return None


def looks_along_plus_normal(camera, frame, *, atol: float = 1e-6) -> bool:
    """True when the eye sits on the plane's +normal side."""
    basis = right_handed_basis(frame)
    direction = camera_direction(camera)
    if basis is None or direction is None:
        return False
    return _dot(direction, basis[2]) >= 1.0 - atol


def camera_frame_is_right_handed(camera, frame, *, atol: float = 1e-6) -> bool:
    """True when screen right × up points along +normal (not mirrored)."""
    basis = right_handed_basis(frame)
    if camera is None or basis is None:
        return False
    try:
        from kenforma.gpu.view_basis import pole_safe_basis

        eye = camera.position()
        target = getattr(camera, 'target')
        up = camera.derived_up() if hasattr(camera, 'derived_up') else (
            getattr(camera, 'view_up', None) or basis[1])
        _forward, right, screen_up = pole_safe_basis(eye, target, up)
        handed = _dot(_cross(tuple(right), tuple(screen_up)), basis[2])
        return handed > atol
    except (AttributeError, TypeError, ValueError):
        return False


def write_pose_with_up(camera, pose: CameraPose) -> bool:
    """Restore azimuth / elevation / distance / target / view_up."""
    if not write_pose(camera, pose):
        return False
    if hasattr(camera, 'view_up'):
        camera.view_up = pose.up
    return True


def _plane_objects(part) -> list:
    found = []
    for attr in ('XY_plane', 'XZ_plane', 'YZ_plane'):
        plane = getattr(part, attr, None)
        if plane is not None:
            found.append(plane)
    for plane in getattr(part, 'datum_planes', ()) or ():
        if plane is not None:
            found.append(plane)
    return found


def _sitting_plane_name(placed) -> str:
    ident = str(getattr(placed, 'identifier', '') or '')
    return {
        'XY': 'XY_plane',
        'XZ': 'XZ_plane',
        'YZ': 'YZ_plane',
    }.get(ident, ident)


@dataclass
class VisibilitySnapshot:
    planes: dict = field(default_factory=dict)
    sketches: dict = field(default_factory=dict)
    axis_triad: bool = True
    ghost_solids: bool = False
    dim_others: bool = False
    presentation: bool = True
    dimensions: bool = True
    datum_axes: bool = True
    datum_points: bool = True
    pmi: bool = True


@dataclass
class EntrySession:
    camera: Optional[CameraPose] = None
    visibility: Optional[VisibilitySnapshot] = None
    end_pose: Optional[CameraPose] = None
    anim: object = None
    # True only after Auto Normal To animated the eye on entry.
    # View ▸ Normal To is an on-demand look, not an Auto entry.
    moved_camera: bool = False
    # True after the user orbited, panned or zoomed (or after
    # look_normal_to saw the eye leave end_pose). Exit then keeps
    # the live camera.
    user_adjusted: bool = False
    # ``document_camera_fitted`` when the snapshot was taken. False
    # means a later solid can latch fitted while sitting; Exit then
    # keeps this orientation and refits distance / target (#3189).
    fitted_at_entry: bool = False
    # World AABB of the sitting sketch, snapped just before Exit
    # clears the plane. Restore fits when this box is off-screen.
    exit_sketch_aabb: object = None


def _read_visibility(window) -> VisibilitySnapshot:
    from kenforma.ui.sketch_overlay import plane_is_visible

    part = getattr(window, '_last_part', None)
    planes = {}
    for plane in _plane_objects(part):
        planes[str(getattr(plane, 'name', plane))] = bool(
            plane_is_visible(plane))
    sketches = {}
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        name = str(getattr(feat, 'name', '') or id(feat))
        sketches[name] = bool(getattr(feat, 'visible', False))
    viewport = getattr(window, '_viewport', None)
    axis = True
    presentation = True
    dimensions = True
    datum_axes = True
    datum_points = True
    pmi = True
    if viewport is not None:
        axis = bool(getattr(viewport, '_axis_triad_pref', True))
        presentation = True
        pres = getattr(viewport, 'presentation_visible', True)
        if callable(pres):
            try:
                presentation = bool(pres())
            except (AttributeError, RuntimeError, TypeError):
                presentation = True
        else:
            presentation = bool(pres)
        overlay = None
        getter = getattr(viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        if overlay is None:
            gl = getattr(viewport, '_gl_widget', None)
            overlay = getattr(gl, '_overlay', None)
        if overlay is not None:
            dimensions = not bool(getattr(overlay, '_hide_dimensions', False))
            datum_axes = not bool(getattr(overlay, '_hide_datum_axes', False))
            datum_points = not bool(getattr(overlay, '_hide_datum_points', False))
            pmi_reader = getattr(overlay, 'pmi_visible', None)
            if callable(pmi_reader):
                try:
                    pmi = bool(pmi_reader())
                except (AttributeError, RuntimeError, TypeError):
                    pmi = not bool(getattr(overlay, '_hide_pmi', False))
            else:
                pmi = not bool(getattr(overlay, '_hide_pmi', False))
    return VisibilitySnapshot(
        planes=planes,
        sketches=sketches,
        axis_triad=axis,
        ghost_solids=bool(getattr(viewport, 'sketch_solids_ghosted', False)),
        dim_others=bool(getattr(viewport, 'sketch_others_dimmed', False)),
        presentation=presentation,
        dimensions=dimensions,
        datum_axes=datum_axes,
        datum_points=datum_points,
        pmi=pmi,
    )


def _apply_entry_visibility(window, placed) -> None:
    from kenforma.ui.sketch_overlay import set_plane_visible

    part = getattr(window, '_last_part', None)
    wanted = entry_plane_visibility(
        (str(getattr(plane, 'name', plane)) for plane in _plane_objects(part)),
        placed,
    )
    for plane in _plane_objects(part):
        name = str(getattr(plane, 'name', plane))
        set_plane_visible(plane, bool(wanted.get(name, False)))
    viewport = getattr(window, '_viewport', None)
    if viewport is None:
        return
    hide_triad = getattr(viewport, 'set_axis_triad_session_hidden', None)
    if callable(hide_triad):
        hide_triad(True)
    apply = getattr(viewport, 'set_sketch_session_display', None)
    if callable(apply):
        apply(dim_others=True, ghost_solids=True)
    pres = getattr(viewport, 'set_presentation_visible', None)
    if callable(pres):
        pres(False)
    hide_pmi = getattr(window, 'set_pmi_session_hidden', None)
    if callable(hide_pmi):
        hide_pmi(True)
    _set_overlay_isolation(viewport, hide=True)
    tree = getattr(viewport, '_feature_tree_widget', None)
    rebuild = getattr(tree, '_rebuild_tree', None)
    if callable(rebuild):
        try:
            rebuild()
        except (AttributeError, RuntimeError, TypeError):
            pass


#: Consumer params that hide a sketch. Graph keys plus loft
#: sections, a sweep spine, a revolve axis, and a hole profile.
_CONSUMER_KEYS = (
    'sketch', 'sketch_start', 'sketch_end',
    'spine', 'path_feature',
    'sketches', 'guides',
    'axis',
)

#: QSettings group. One map per document path (#3390 AC).
VISIBILITY_SETTING = 'idleSketchVisibility'


def sketch_lineno(feat=None, *, func=None, source=None, name: str = '') -> int:
    """Assignment lineno of the sketch ``def`` (#3378 / #3235)."""
    n = int(getattr(feat, 'lineno', 0) or 0)
    if n:
        return n
    for item in (func, getattr(feat, 'func', None)):
        code = getattr(item, '__code__', None)
        n = int(getattr(code, 'co_firstlineno', 0) or 0)
        if n:
            return n
        closed = _closure_func(item)
        code = getattr(closed, '__code__', None)
        n = int(getattr(code, 'co_firstlineno', 0) or 0)
        if n:
            return n
    if source and name:
        return _lineno_from_source(source, name)
    return 0


def _closure_func(wrapper):
    if wrapper is None or not callable(wrapper):
        return None
    try:
        import inspect
        return inspect.getclosurevars(wrapper).nonlocals.get('func')
    except (TypeError, ValueError):
        return None


def _lineno_from_source(source: str, name: str) -> int:
    import ast
    try:
        tree = ast.parse(source)
    except (SyntaxError, TypeError, ValueError):
        return 0
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return int(getattr(node, 'lineno', 0) or 0)
    return 0


def body_key(feat=None, *, sketch=None, func=None, source=None,
             name: str = '') -> tuple:
    """#3378 body fingerprint: authored ``name=`` members, else dump.

    Prefer the written ``def`` when source is available so an
    auto-named entity (``L0``) after our own stroke does not drop a
    stored eye (#3390 B5).
    """
    nm = (
        name
        or str(getattr(feat, 'name', '') or '')
        or str((getattr(feat, 'params', None) or {}).get('function') or '')
        or str(getattr(func, '__name__', '') or '')
    )
    if source and nm:
        line = sketch_lineno(feat, func=func, source=source, name=nm)
        if line:
            try:
                from kenforma.ui.sketch_emit import _body_key_after_write
            except ImportError:
                _body_key_after_write = None
            if _body_key_after_write is not None:
                written = _body_key_after_write(source, line)
                if written:
                    return tuple(written)
        dumped = _dump_def_body(source, nm)
        if dumped:
            return (dumped,)
    sk = sketch
    if sk is None and feat is not None:
        sk = (getattr(feat, 'params', None) or {}).get('sketch')
    names = []
    if sk is not None and not isinstance(sk, str):
        names = [
            str(getattr(entity, 'name', '') or '')
            for entity in getattr(sk, 'entities', ()) or ()
        ]
    authored = tuple(n for n in names if n and n != 'origin')
    if authored:
        return authored
    if source and nm:
        dumped = _dump_def_body(source, nm)
        return (dumped,) if dumped else ()
    closed = _closure_func(func)
    if closed is not None:
        try:
            import inspect
            src = inspect.getsource(closed)
        except (OSError, TypeError):
            src = ''
        if src:
            dumped = _dump_def_body(src, name or closed.__name__)
            if dumped:
                return (dumped,)
    return ()


def _dump_def_body(source: str, name: str) -> str:
    import ast
    try:
        tree = ast.parse(source)
    except (SyntaxError, TypeError, ValueError):
        return ''
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.dump(
                ast.Module(body=list(node.body), type_ignores=[]),
                annotate_fields=True)
    return ''


def sketch_identity(feat=None, *, sketch=None, func=None, source=None,
                    name: str = '') -> tuple:
    """``(lineno, body_key)`` — the #3378 pin, not the function name."""
    nm = (
        name
        or str(getattr(feat, 'name', '') or '')
        or str((getattr(feat, 'params', None) or {}).get('function') or '')
        or str(getattr(func, '__name__', '') or '')
    )
    lineno = sketch_lineno(feat, func=func, source=source, name=nm)
    key = body_key(
        feat, sketch=sketch, func=func, source=source, name=nm)
    if lineno or key:
        return (lineno, key)
    return (0, (nm,) if nm else ())


def identity_to_str(ident) -> str:
    lineno, body = ident if isinstance(ident, tuple) and ident else (0, ())
    return f'{int(lineno or 0)}|{"/".join(str(p) for p in body)}'


def identity_from_str(text: str) -> tuple:
    raw = str(text or '')
    lineno_s, _, rest = raw.partition('|')
    try:
        lineno = int(lineno_s)
    except (TypeError, ValueError):
        lineno = 0
    body = tuple(p for p in rest.split('/') if p)
    return (lineno, body)


def rename_body_holds(cand_key, stamped, peer_keys=()) -> bool:
    """True when a name change is still the pinned body (#3378)."""
    cand = tuple(cand_key or ())
    stamp = tuple(stamped or ())
    if not cand or not stamp or cand != stamp:
        return False
    return all(tuple(peer or ()) != cand for peer in peer_keys)


def sketch_is_consumed(part, feat) -> bool:
    """True when a later feature uses ``feat`` as a profile or path.

    Graph keys (``sketch`` / ``sketch_start`` / ``sketch_end`` /
    ``path_feature`` / ``guides``) plus loft ``sketches``, a sweep
    ``spine``, a revolve ``axis``, and a hole's profile. Identity
    matches a rename of the same body (#3378). No Qt.
    """
    if part is None or feat is None:
        return False
    name = str(getattr(feat, 'name', '') or '')
    if name:
        try:
            from kenforma.ui.feature_dag import feature_dag

            used_by = feature_dag(part).node(name).used_by
        except (KeyError, TypeError, AttributeError):
            used_by = ()
        if used_by:
            return True
    ident = sketch_identity(feat)
    sketch_obj = (getattr(feat, 'params', None) or {}).get('sketch')
    for other in getattr(part, 'features', ()) or ():
        if other is feat or getattr(other, 'kind', '') == 'sketch':
            continue
        params = getattr(other, 'params', None) or {}
        for key in _CONSUMER_KEYS:
            if _refers_to_sketch(params.get(key), feat, sketch_obj, ident):
                return True
    return False


def _refers_to_sketch(value, feat, sketch_obj, ident) -> bool:
    if value is None:
        return False
    if isinstance(value, (list, tuple)):
        return any(
            _refers_to_sketch(item, feat, sketch_obj, ident)
            for item in value)
    if value is feat or value is sketch_obj:
        return True
    name = str(getattr(feat, 'name', '') or '')
    if isinstance(value, str):
        if name and value == name:
            return True
        other = sketch_identity(name=value)
        return _idents_match(other, ident)
    other = sketch_identity(
        value if getattr(value, 'kind', '') == 'sketch' else None,
        sketch=value if not getattr(value, 'kind', None) else None,
        func=value if callable(value) else None,
        name=str(getattr(value, 'name', '') or ''),
    )
    if _idents_match(other, ident):
        return True
    return str(getattr(value, 'name', '') or '') == name


def _idents_match(left, right) -> bool:
    """True when lineno and body agree, or the body holds after a shift.

    A lineno match alone is not enough: after an insert the sketch
    that now sits on that line may be a different body (#3390 B4).
    Re-pin to the body when the line moves.
    """
    if not left or not right:
        return False
    if left == right:
        return True
    # lineno ∧ body, or body-only after a line shift (#3390 B4).
    return bool(
        (left[0] and left[0] == right[0]
         and rename_body_holds(left[1], right[1]))
        or rename_body_holds(left[1], right[1])
    )


def user_sketch_visibility(host) -> dict:
    """Identity → user-set eye. Empty when the user has not toggled."""
    viewport = _visibility_host(host)
    store = getattr(viewport, '_user_sketch_visibility', None)
    if store is None:
        return {}
    return dict(store)


def override_for_sketch(host, feat=None, *, sketch=None, func=None,
                        name: str = '', source=None, ident=None):
    """Recorded eye for this identity, or None."""
    source = source or _source_of(host)
    ident = ident or sketch_identity(
        feat, sketch=sketch, func=func, source=source, name=name)
    live = getattr(_visibility_host(host), '_user_sketch_visibility', None)
    if live is None:
        return None
    if ident in live:
        return bool(live[ident])
    nm = name or str(getattr(feat, 'name', '') or '')
    for key, visible in list(live.items()):
        if not isinstance(key, tuple):
            if str(key) == nm:
                return bool(visible)
            continue
        if _idents_match(key, ident):
            shown = bool(visible)
            if key != ident:
                live.pop(key, None)
                live[ident] = shown
            return shown
    return None


def rebind_user_sketch_visibility(host, old_ident, new_ident, *,
                                  feat=None, name: str = '') -> None:
    """Move a stored eye onto the post-write identity (#3390 B5).

    Our own SourceEdit restamps ``(lineno, body_key)``. A hide or
    show keyed to the pre-write identity must follow that stamp.
    External or text edits may still drop it.
    """
    if not new_ident or new_ident == (0, ()):
        return
    if old_ident == new_ident and feat is None and not name:
        return
    live = getattr(_visibility_host(host), '_user_sketch_visibility', None)
    if live is None:
        return
    candidates = [old_ident]
    if feat is not None or name:
        candidates.append(sketch_identity(
            feat, source=_source_of(host), name=name))
    shown = None
    found = False
    for key in list(live):
        if not isinstance(key, tuple):
            continue
        if key == new_ident:
            shown = bool(live[key])
            found = True
            continue
        if any(
                cand and (key == cand or _idents_match(key, cand))
                for cand in candidates):
            shown = bool(live.pop(key))
            found = True
    if not found:
        return
    live[new_ident] = bool(shown)
    persist_user_sketch_visibility(host)


def remember_user_sketch_visibility(host, feature, visible, *,
                                    ident=None, name: str = '') -> None:
    """Record an eye toggle. Planes and a missing identity are ignored."""
    kind = str(getattr(feature, 'kind', '') or '') if feature is not None else ''
    if feature is not None and kind not in ('sketch', 'idle_sketch'):
        return
    source = _source_of(host)
    nm = name or str(getattr(feature, 'name', '') or '')
    ident = ident or sketch_identity(feature, source=source, name=nm)
    if ident == (0, ()):
        return
    viewport = _visibility_host(host)
    store = getattr(viewport, '_user_sketch_visibility', None)
    if store is None:
        viewport._user_sketch_visibility = {}
        store = viewport._user_sketch_visibility
    # Drop stale name-only keys for this sketch.
    if nm in store:
        store.pop(nm, None)
    store[ident] = bool(visible)
    persist_user_sketch_visibility(host)


def document_visibility_key(host) -> str:
    """Stable per-document key. A path when saved; unsaved uses the warm id."""
    window = _window_of(host)
    path = getattr(window, '_file_path', None)
    if path:
        return str(path)
    warm = getattr(window, '_warm_document_id', None) or getattr(
        _visibility_host(host), '_visibility_doc_key', '') or 'new'
    return f'unsaved:{warm}'


def persist_user_sketch_visibility(host, key=None) -> None:
    """Write the in-memory map under ``key`` (current document default)."""
    import json

    settings = _settings_of(host)
    if settings is None:
        return
    store_key = key or document_visibility_key(host)
    if not store_key:
        return
    encoded = {}
    for ident, visible in user_sketch_visibility(host).items():
        if isinstance(ident, tuple):
            encoded[identity_to_str(ident)] = bool(visible)
        else:
            encoded[str(ident)] = bool(visible)
    settings.setValue(
        f'{VISIBILITY_SETTING}/{store_key}', json.dumps(encoded))
    try:
        settings.sync()
    except (AttributeError, RuntimeError):
        pass
    viewport = _visibility_host(host)
    viewport._visibility_doc_key = store_key


def load_user_sketch_visibility(host, key=None) -> dict:
    """Identity map stored for ``key``, or empty."""
    import json

    settings = _settings_of(host)
    if settings is None:
        return {}
    store_key = key or document_visibility_key(host)
    raw = settings.value(f'{VISIBILITY_SETTING}/{store_key}', '')
    if not raw:
        return {}
    if isinstance(raw, dict):
        payload = raw
    else:
        try:
            payload = json.loads(str(raw))
        except (TypeError, ValueError):
            return {}
    found = {}
    for text, visible in (payload or {}).items():
        if '|' in str(text):
            found[identity_from_str(str(text))] = bool(visible)
        else:
            found[str(text)] = bool(visible)
    return found


def switch_document_visibility(host, *, persist: bool = True) -> None:
    """Persist the document we are leaving; load the one now open.

    New / Open / Close call this. They must not wipe another
    document's stored eye map (#3390). ``persist=False`` when the
    caller already wrote the previous key (after reminting the
    unsaved warm id).
    """
    viewport = _visibility_host(host)
    if persist:
        prev = getattr(viewport, '_visibility_doc_key', None)
        persist_user_sketch_visibility(host, key=prev)
    nxt = document_visibility_key(host)
    viewport._visibility_doc_key = nxt
    store = getattr(viewport, '_user_sketch_visibility', None)
    if store is None:
        viewport._user_sketch_visibility = {}
        store = viewport._user_sketch_visibility
    store.clear()
    store.update(load_user_sketch_visibility(host, key=nxt))
    setter = getattr(viewport, 'set_idle_sketches', None)
    if callable(setter):
        setter(())


def clear_user_sketch_visibility(host) -> None:
    """Switch away from this document's in-memory map. Persist first."""
    switch_document_visibility(host)


def _settings_of(host):
    window = _window_of(host)
    getter = getattr(window, '_settings', None)
    if callable(getter):
        try:
            return getter()
        except (AttributeError, RuntimeError, TypeError):
            return None
    return None


def _source_of(host) -> str:
    window = _window_of(host)
    editor = getattr(window, '_editor', None)
    if editor is not None:
        getter = getattr(editor, 'text', None)
        if callable(getter):
            try:
                return str(getter() or '')
            except (AttributeError, RuntimeError, TypeError):
                return ''
    return str(getattr(window, '_sketch_run_source', '') or '')


def _visibility_host(host):
    viewport = getattr(host, '_viewport', None)
    return viewport if viewport is not None else host


def _feature_is_frozen(part, feat) -> bool:
    probe = getattr(part, '_feature_is_frozen', None)
    return bool(callable(probe) and probe(feat))


def _set_sketch_display_visible(part, feat, shown: bool) -> None:
    """Idle/eye visibility. Skip frozen modelling attributes."""
    if _feature_is_frozen(part, feat):
        return
    feat.visible = bool(shown)


def apply_idle_sketch_visibility(host, part=None, *, sitting: bool = False
                                 ) -> None:
    """Unconsumed sketches show; consumed stay hidden; user eye wins.

    Sitting leaves FeatureNode.visible alone so the sitting overlay
    is the only stroke (#3390). Idle (uncalled) sketches are pushed
    onto the overlay when not sitting. Overrides are keyed by the
    #3378 identity pin. Frozen features keep the kernel guard: this
    path does not write ``FeatureNode.visible`` on them.
    """
    viewport = _visibility_host(host)
    window = _window_of(host)
    part = (
        part
        or getattr(window, '_last_part', None)
        or getattr(host, '_last_part', None)
        or getattr(viewport, '_part', None)
    )
    if sitting or getattr(viewport, 'sketch_plane', None) is not None:
        _push_idle_sketches(host, ())
        _sync_idle_tree_rows(host, idle_sketch_tree_items(host, part))
        return
    source = _source_of(host)
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        shown = override_for_sketch(host, feat, source=source)
        if shown is None:
            shown = not sketch_is_consumed(part, feat)
        _set_sketch_display_visible(part, feat, bool(shown))
    catalog = idle_sketch_tree_items(host, part)
    _push_idle_sketches(host, idle_sketch_draw_items(host, part, catalog=catalog))
    _sync_idle_tree_rows(host, catalog)
    _sync_sketches_menu(host)


def _window_of(host):
    """The main window that owns ``_sketch_run``, or ``host``."""
    node = host
    for _ in range(8):
        if node is None:
            return host
        if getattr(node, '_editor', None) is not None and hasattr(
                node, '_file_path'):
            return node
        if getattr(node, '_sketch_run', None) is not None:
            return node
        if getattr(node, '_last_part', None) is not None and hasattr(
                node, '_editor'):
            return node
        parent = getattr(node, 'parent', None)
        node = parent() if callable(parent) else parent
    return host


def idle_sketch_tree_items(host, part=None) -> tuple:
    """Uncalled ``@part.sketch`` wrappers, including hidden ones (#3416).

    Hidden rows stay in the feature tree so the eye can show them
    again. ``idle_sketch_draw_items`` drops those for the overlay.
    """
    window = _window_of(host)
    run = getattr(window, '_sketch_run', None) or getattr(
        host, '_sketch_run', None)
    table = getattr(run, 'idle_sketches', None) or {}
    if not table:
        return ()
    viewport = _visibility_host(host)
    part = (
        part
        or getattr(window, '_last_part', None)
        or getattr(host, '_last_part', None)
        or getattr(run, 'part', None)
        or getattr(viewport, '_part', None)
    )
    source = _source_of(host)
    namespace = getattr(run, 'namespace', None) or {}
    known = {
        sketch_identity(feat, source=source)
        for feat in getattr(part, 'features', ()) or ()
        if getattr(feat, 'kind', '') == 'sketch'
    }
    items = []
    for (func, plane), sketch in table.items():
        name = str(func or '')
        if not name:
            continue
        wrapper = namespace.get(name)
        ident = sketch_identity(
            func=wrapper, sketch=sketch, source=source, name=name)
        if ident in known:
            continue
        shown = override_for_sketch(
            host, sketch=sketch, func=wrapper, name=name, source=source)
        if sketch is None or isinstance(sketch, str):
            continue
        frame = frame_for_idle_plane(plane, part)
        if frame is None:
            continue
        items.append(IdleSketchRow(
            name=name,
            ident=ident,
            visible=shown is not False,
            sketch=sketch,
            frame=frame,
        ))
    return tuple(items)


def idle_sketch_draw_items(host, part=None, *, catalog=None) -> tuple:
    """Uncalled ``@part.sketch`` wrappers to stroke after Exit.

    Keyed by the #3378 identity pin. A FeatureNode of the same
    identity is already on ``_draw_sketches``; a user hide drops
    the stroke, not the tree row.
    """
    rows = catalog if catalog is not None else idle_sketch_tree_items(
        host, part)
    items = []
    for row in rows:
        if not getattr(row, 'visible', True):
            continue
        sketch = getattr(row, 'sketch', None)
        frame = getattr(row, 'frame', None)
        if sketch is None or frame is None:
            continue
        items.append((row.name, sketch, frame, row.ident))
    return tuple(items)


def set_all_sketch_visibility(host, visible: bool) -> None:
    """Show or hide unconsumed sketches. Consumed stay hidden.

    Show All must not write a per-sketch override for a FeatureNode
    a later feature consumed — those stay at the default hide.
    Hide All still hides unconsumed sketches and idle rows.
    Eye hide and Show All stay outside undo.
    """
    window = _window_of(host)
    viewport = _visibility_host(host)
    part = (
        getattr(window, '_last_part', None)
        or getattr(host, '_last_part', None)
        or getattr(viewport, '_part', None)
    )
    shown = bool(visible)
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if sketch_is_consumed(part, feat):
            continue
        _set_sketch_display_visible(part, feat, shown)
        remember_user_sketch_visibility(host, feat, shown)
    for row in idle_sketch_tree_items(host, part):
        remember_user_sketch_visibility(
            host, None, shown, ident=row.ident, name=row.name)
    apply_idle_sketch_visibility(host, part)
    tree = getattr(viewport, '_feature_tree_widget', None)
    sync = getattr(tree, 'sync_sketch_eyes', None)
    if callable(sync):
        sync()
    _sync_sketches_menu(host)


def unconsumed_sketches_visible(host) -> bool:
    """True when any unconsumed feature or idle sketch is shown."""
    window = _window_of(host)
    viewport = _visibility_host(host)
    part = (
        getattr(window, '_last_part', None)
        or getattr(host, '_last_part', None)
        or getattr(viewport, '_part', None)
    )
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if sketch_is_consumed(part, feat):
            continue
        if bool(getattr(feat, 'visible', False)):
            return True
    for row in idle_sketch_tree_items(host, part):
        if getattr(row, 'visible', True):
            return True
    return False


def _sync_sketches_menu(host) -> None:
    window = _window_of(host)
    sync = getattr(window, '_sync_sketches_visible_action', None)
    if callable(sync):
        sync()


def usable_aabb(box):
    """``box`` when it has a spannable side, else None."""
    if not box:
        return None
    try:
        lo, hi = box
        span = max(float(hi[i]) - float(lo[i]) for i in range(3))
    except (TypeError, ValueError, IndexError):
        return None
    if span <= MIN_FITTABLE_SPAN_M:
        return None
    return (
        (float(lo[0]), float(lo[1]), float(lo[2])),
        (float(hi[0]), float(hi[1]), float(hi[2])),
    )


def union_aabb(*boxes):
    """Union of usable AABBs, or None."""
    lo = hi = None
    for box in boxes:
        usable = usable_aabb(box)
        if usable is None:
            continue
        a, b = usable
        if lo is None:
            lo, hi = [a[0], a[1], a[2]], [b[0], b[1], b[2]]
            continue
        lo = [min(x, y) for x, y in zip(lo, a)]
        hi = [max(x, y) for x, y in zip(hi, b)]
    if lo is None:
        return None
    return (float(lo[0]), float(lo[1]), float(lo[2])), (
        float(hi[0]), float(hi[1]), float(hi[2]))


def visible_sketch_aabb(host, part=None):
    """World AABB of visible feature and idle sketches, or None."""
    window = _window_of(host)
    viewport = _visibility_host(host)
    part = (
        part
        or getattr(window, '_last_part', None)
        or getattr(host, '_last_part', None)
        or getattr(viewport, '_part', None)
    )
    boxes = []
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if not bool(getattr(feat, 'visible', False)):
            continue
        boxes.append(_feature_sketch_aabb(feat))
    for row in idle_sketch_tree_items(host, part):
        if not getattr(row, 'visible', True):
            continue
        boxes.append(_sketch_frame_aabb(row.sketch, row.frame))
    return union_aabb(*boxes)


def _feature_sketch_aabb(feat):
    sketch = (getattr(feat, 'params', None) or {}).get('sketch')
    if sketch is None or isinstance(sketch, str):
        return None
    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    return _sketch_frame_aabb(sketch, sketch_frame_for_node(feat))


def _sketch_frame_aabb(sketch, frame):
    if sketch is None or frame is None:
        return None
    uv = _sketch_uv_bbox(sketch)
    if uv is None:
        return None
    umin, umax, vmin, vmax = uv
    from kenforma.ui.sketch_draw import world_from_uv

    pts = (
        world_from_uv(frame, umin, vmin),
        world_from_uv(frame, umax, vmin),
        world_from_uv(frame, umin, vmax),
        world_from_uv(frame, umax, vmax),
    )
    try:
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        zs = [float(p[2]) for p in pts]
    except (TypeError, ValueError, IndexError):
        return None
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def _sketch_uv_bbox(sketch):
    """Axis-aligned profile box in sketch u/v, or None."""
    us, vs = [], []

    def _xy(point):
        if point is None:
            return
        try:
            us.append(float(point.x))
            vs.append(float(point.y))
        except (AttributeError, TypeError, ValueError):
            return

    for point in (getattr(sketch, '_points', None) or {}).values():
        if _point_is_origin(sketch, point):
            continue
        _xy(point)
    for line in (getattr(sketch, '_lines', None) or {}).values():
        _xy(getattr(line, 'start', None))
        _xy(getattr(line, 'end', None))
    for circ in (getattr(sketch, '_circles', None) or {}).values():
        try:
            radius = float(circ.radius)
            us += [float(circ.center.x) - radius, float(circ.center.x) + radius]
            vs += [float(circ.center.y) - radius, float(circ.center.y) + radius]
        except (AttributeError, TypeError, ValueError):
            continue
    for arc in (getattr(sketch, '_arcs', None) or {}).values():
        try:
            radius = float(arc.radius)
            us += [float(arc.center.x) - radius, float(arc.center.x) + radius]
            vs += [float(arc.center.y) - radius, float(arc.center.y) + radius]
        except (AttributeError, TypeError, ValueError):
            continue
    for polyline in (getattr(sketch, '_polylines', None) or {}).values():
        getter = getattr(polyline, 'bounding_box_si', None)
        if not callable(getter):
            continue
        try:
            xmin, ymin, xmax, ymax = getter()
        except (TypeError, ValueError):
            continue
        us += [float(xmin), float(xmax)]
        vs += [float(ymin), float(ymax)]
    for ell in (getattr(sketch, '_ellipses', None) or {}).values():
        getter = getattr(ell, 'bounding_box_si', None)
        if callable(getter):
            try:
                xmin, ymin, xmax, ymax = getter()
            except (TypeError, ValueError):
                continue
            us += [float(xmin), float(xmax)]
            vs += [float(ymin), float(ymax)]
            continue
        try:
            cx, cy = float(ell.center.x), float(ell.center.y)
            major = float(ell.semi_major)
            us += [cx - major, cx + major]
            vs += [cy - major, cy + major]
        except (AttributeError, TypeError, ValueError):
            continue
    for curve in (getattr(sketch, '_curves', None) or {}).values():
        getter = getattr(curve, 'evaluate', None)
        if not callable(getter):
            continue
        try:
            samples = getter()
        except (AttributeError, TypeError, ValueError):
            continue
        if samples is None:
            continue
        for pt in samples:
            try:
                us.append(float(pt[0]))
                vs.append(float(pt[1]))
            except (TypeError, ValueError, IndexError):
                continue
    _extend_uv_with_slots(sketch, us, vs)
    if not us or not vs:
        return None
    return (min(us), max(us), min(vs), max(vs))


def _extend_uv_with_slots(sketch, us, vs) -> None:
    """Expand ``us`` / ``vs`` by slot stadiums (ellipses/splines have their own)."""
    for c1, c2, radius in _slot_centres(sketch):
        try:
            x1, y1 = float(c1[0]), float(c1[1])
            x2, y2 = float(c2[0]), float(c2[1])
            r = float(radius)
        except (TypeError, ValueError, IndexError):
            continue
        us += [x1 - r, x1 + r, x2 - r, x2 + r]
        vs += [y1 - r, y1 + r, y2 - r, y2 + r]


def _point_is_origin(sketch, point) -> bool:
    """True when ``point`` is ``sketch``'s origin object, not a name match."""
    checker = getattr(sketch, 'is_origin', None)
    if not callable(checker):
        return False
    try:
        return bool(checker(point))
    except (AttributeError, TypeError, ValueError):
        return False


def _slot_centres(sketch):
    """``(c1, c2, radius)`` for dedicated slots and connected stadiums.

    Two equal-radius half-arcs are a slot only when two lines join
    their ends. Unconnected twins must not invent stadium walls or
    inflate the Fit box.
    """
    found = []
    for slot in (getattr(sketch, '_slots', None) or {}).values():
        c1 = getattr(slot, 'c1', None) or getattr(slot, 'start', None)
        c2 = getattr(slot, 'c2', None) or getattr(slot, 'end', None)
        radius = getattr(slot, 'radius', None)
        if c1 is None or c2 is None or radius is None:
            continue
        try:
            a = (float(c1[0]), float(c1[1]))
            b = (float(c2[0]), float(c2[1]))
            found.append((a, b, float(radius)))
        except (TypeError, ValueError, IndexError):
            continue
    lines = list((getattr(sketch, '_lines', None) or {}).values())
    arcs = []
    for arc in (getattr(sketch, '_arcs', None) or {}).values():
        try:
            sweep = float(arc.sweep_angle)
            radius = float(arc.radius)
            centre = (float(arc.center.x), float(arc.center.y))
        except (AttributeError, TypeError, ValueError):
            continue
        if radius <= 0.0 or abs(abs(sweep) - math.pi) > 0.2:
            continue
        arcs.append((arc, centre, radius))
    for i, (arc_a, c1, r1) in enumerate(arcs):
        for arc_b, c2, r2 in arcs[i + 1:]:
            if abs(r1 - r2) > 1e-9:
                continue
            if not _arcs_joined_by_lines(arc_a, arc_b, lines):
                continue
            found.append((c1, c2, r1))
    return found


def _xy_of(point):
    if point is None:
        return None
    try:
        return (float(point.x), float(point.y))
    except (AttributeError, TypeError, ValueError):
        return None


def _near_uv(a, b, tol: float = 1e-7) -> bool:
    if a is None or b is None:
        return False
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _line_joins(line, p, q) -> bool:
    start = _xy_of(getattr(line, 'start', None))
    end = _xy_of(getattr(line, 'end', None))
    return (
        (_near_uv(start, p) and _near_uv(end, q))
        or (_near_uv(start, q) and _near_uv(end, p))
    )


def _arcs_joined_by_lines(arc_a, arc_b, lines) -> bool:
    """True when two lines connect the two semicircle ends (a stadium)."""
    a1 = _xy_of(getattr(arc_a, 'start', None))
    a2 = _xy_of(getattr(arc_a, 'end', None))
    b1 = _xy_of(getattr(arc_b, 'start', None))
    b2 = _xy_of(getattr(arc_b, 'end', None))
    if None in (a1, a2, b1, b2):
        return False
    pairs = ((a1, b1), (a1, b2), (a2, b1), (a2, b2))
    hits = 0
    for line in lines:
        if any(_line_joins(line, p, q) for p, q in pairs):
            hits += 1
        if hits >= 2:
            return True
    return False


def frame_for_idle_plane(plane, part=None):
    """World frame for an ``idle_sketches`` plane key, or None."""
    if not plane:
        return None
    kind = plane[0]
    if kind == 'face':
        handle = plane[1] if len(plane) > 1 else None
        if not handle:
            return None
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.ui.sketch_on_plane import frame_from_face

        face = named_face_frame(part, handle) if part is not None else None
        return frame_from_face(face) if face is not None else None
    if kind != 'plane' or len(plane) < 2:
        return None
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    offset = float(plane[2]) if len(plane) > 2 else 0.0
    return sketch_plane_frame(plane[1], offset)


def _push_idle_sketches(host, items) -> None:
    viewport = _visibility_host(host)
    setter = getattr(viewport, 'set_idle_sketches', None)
    if callable(setter):
        setter(items)
        return
    overlay = None
    getter = getattr(viewport, '_sketch_overlay', None)
    if callable(getter):
        try:
            overlay = getter()
        except (AttributeError, RuntimeError, TypeError):
            overlay = None
    if overlay is None:
        return
    apply = getattr(overlay, 'set_idle_sketches', None)
    if callable(apply):
        apply(items)


def _sync_idle_tree_rows(host, items) -> None:
    viewport = _visibility_host(host)
    tree = getattr(viewport, '_feature_tree_widget', None)
    setter = getattr(tree, 'set_idle_sketches', None)
    if callable(setter):
        setter(items)


def _restore_visibility(window, snap: VisibilitySnapshot) -> None:
    from kenforma.ui.sketch_overlay import set_plane_visible

    part = getattr(window, '_last_part', None)
    planes = {str(getattr(p, 'name', p)): p for p in _plane_objects(part)}
    for name, visible in snap.planes.items():
        plane = planes.get(name)
        if plane is not None:
            set_plane_visible(plane, bool(visible))
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        name = str(getattr(feat, 'name', '') or id(feat))
        if name in snap.sketches:
            _set_sketch_display_visible(part, feat, bool(snap.sketches[name]))
    apply_idle_sketch_visibility(window, part)
    viewport = getattr(window, '_viewport', None)
    if viewport is None:
        return
    hide_triad = getattr(viewport, 'set_axis_triad_session_hidden', None)
    if callable(hide_triad):
        hide_triad(False)
    apply = getattr(viewport, 'set_sketch_session_display', None)
    if callable(apply):
        apply(dim_others=bool(snap.dim_others),
              ghost_solids=bool(snap.ghost_solids))
    pres = getattr(viewport, 'set_presentation_visible', None)
    if callable(pres):
        pres(bool(snap.presentation))
    hide_pmi = getattr(window, 'set_pmi_session_hidden', None)
    if callable(hide_pmi):
        hide_pmi(False)
    _set_overlay_isolation(
        viewport, hide=False,
        dimensions=bool(snap.dimensions),
        datum_axes=bool(snap.datum_axes),
        datum_points=bool(snap.datum_points),
        pmi=bool(snap.pmi),
    )
    tree = getattr(viewport, '_feature_tree_widget', None)
    rebuild = getattr(tree, '_rebuild_tree', None)
    if callable(rebuild):
        try:
            rebuild()
        except (AttributeError, RuntimeError, TypeError):
            pass


def _set_overlay_isolation(viewport, *, hide: bool,
                           dimensions: bool = True,
                           datum_axes: bool = True,
                           datum_points: bool = True,
                           pmi: bool = True) -> None:
    overlay = None
    getter = getattr(viewport, '_sketch_overlay', None)
    if callable(getter):
        try:
            overlay = getter()
        except (AttributeError, RuntimeError, TypeError):
            overlay = None
    if overlay is None:
        gl = getattr(viewport, '_gl_widget', None)
        overlay = getattr(gl, '_overlay', None)
    if overlay is None:
        return
    if hide:
        overlay._hide_dimensions = True
        overlay._hide_datum_axes = True
        overlay._hide_datum_points = True
        overlay._hide_pmi = True
    else:
        overlay._hide_dimensions = not bool(dimensions)
        overlay._hide_datum_axes = not bool(datum_axes)
        overlay._hide_datum_points = not bool(datum_points)
        overlay._hide_pmi = not bool(pmi)
    sitting_name = None
    if hide:
        finder = getattr(overlay, '_sitting_sketch_feature', None)
        if callable(finder):
            try:
                feat = finder()
            except (AttributeError, RuntimeError, TypeError):
                feat = None
            sitting_name = getattr(feat, 'name', None)
    keep = bool(getattr(overlay, '_show_sketch_dimensions', False))
    for name, preview in (getattr(viewport, '_previews', None) or {}).items():
        if preview is None:
            continue
        if hide:
            # Sitting sketch's own dims stay. Other sketches hide (#2920).
            preview._hide_dimensions = name != sitting_name
        else:
            preview._hide_dimensions = not keep
    update = getattr(overlay, 'update', None)
    if callable(update):
        try:
            update()
        except (AttributeError, RuntimeError, TypeError):
            pass


def _gl_of(window):
    getter = getattr(window, '_gl', None)
    if callable(getter):
        try:
            gl = getter()
        except (AttributeError, RuntimeError, TypeError):
            gl = None
        else:
            if gl is not None:
                return gl
    viewport = getattr(window, '_viewport', None)
    return getattr(viewport, '_gl_widget', None) if viewport is not None else None


def _camera_of(window):
    gl = _gl_of(window)
    return getattr(gl, '_camera', None) if gl is not None else None


def _refresh_camera_views(window) -> None:
    from kenforma.ui.qt_alive import qt_alive

    if not qt_alive(window):
        return
    viewport = getattr(window, '_viewport', None)
    gl = None
    getter = getattr(window, '_gl', None)
    if callable(getter):
        try:
            gl = getter()
        except (AttributeError, RuntimeError, TypeError):
            gl = None
    for widget in (gl, viewport):
        if widget is None or not qt_alive(widget):
            continue
        update = getattr(widget, 'update', None)
        if callable(update):
            try:
                update()
            except (AttributeError, RuntimeError, TypeError):
                pass
    refresh = getattr(viewport, '_refresh_viewcube', None)
    if callable(refresh) and qt_alive(viewport):
        try:
            refresh()
        except (AttributeError, RuntimeError, TypeError):
            pass


def poses_equivalent(a, b, *, atol: float = 1e-6) -> bool:
    """True when two orbit snapshots match within ``atol``.

    Azimuth wraps through 360°. Used to tell a user orbit / pan /
    zoom from the pose Auto Normal To left behind.
    """
    if a is None or b is None:
        return a is b
    az = abs((float(a.azimuth) - float(b.azimuth) + 180.0) % 360.0 - 180.0)
    if az > atol:
        return False
    if abs(float(a.elevation) - float(b.elevation)) > atol:
        return False
    if abs(float(a.distance) - float(b.distance)) > atol:
        return False
    ta = _as_vec(a.target)
    tb = _as_vec(b.target)
    if ta is None or tb is None:
        return ta is tb
    if any(abs(ta[i] - tb[i]) > atol for i in range(3)):
        return False
    return True


def note_user_camera_adjust(session, current) -> None:
    """Mark the session if ``current`` left the last session-owned pose."""
    if session is None or session.user_adjusted:
        return
    if session.anim is not None or session.end_pose is None:
        return
    if current is not None and not poses_equivalent(current, session.end_pose):
        session.user_adjusted = True


def _document_fitted(window) -> bool:
    viewport = getattr(window, '_viewport', None)
    return bool(getattr(viewport, 'document_camera_fitted', False))


def should_refit_exit(session, viewport=None) -> bool:
    """True when Exit keeps entry orientation but fits the new solid.

    The snapshot was taken with ``document_camera_fitted`` False, and
    a solid then latched fitted while sitting. An already-fitted
    document keeps the exact snapshot pose. GPU reviews the camera
    math; this only decides whether to call ``fit_scene``.
    """
    if session is None or bool(getattr(session, 'fitted_at_entry', False)):
        return False
    return bool(getattr(viewport, 'document_camera_fitted', False))


#: Same floor as ``KenformaGLViewport.MIN_FITTABLE_SPAN_M``.
_MIN_FITTABLE_SPAN_M = 1e-5


def scene_bounds_valid(bounds) -> bool:
    """True when ``bounds`` is a non-empty finite AABB worth fitting.

    Assembly Exit refit uses this before ``fit_scene``. None, a
    non-finite corner, or a span at or below the GL floor stays
    restore-only. No public API.
    """
    if bounds is None:
        return False
    try:
        lo, hi = bounds
        xs = tuple(float(v) for v in lo[:3])
        ys = tuple(float(v) for v in hi[:3])
    except (TypeError, ValueError, IndexError):
        return False
    if len(xs) < 3 or len(ys) < 3:
        return False
    if not all(math.isfinite(v) for v in xs + ys):
        return False
    return max(ys[i] - xs[i] for i in range(3)) > _MIN_FITTABLE_SPAN_M


def _is_assembly_document(window) -> bool:
    viewport = getattr(window, '_viewport', None)
    if getattr(viewport, '_assembly', None) is not None:
        return True
    gl = _gl_of(window)
    if getattr(gl, '_assembly', None) is not None:
        return True
    if getattr(gl, '_assembly_materials', None):
        return True
    result = getattr(window, '_mate_result', None)
    return getattr(result, 'assembly', None) is not None


def _read_scene_bounds(window):
    for host in (_gl_of(window), getattr(window, '_viewport', None)):
        getter = getattr(host, 'scene_bounds', None)
        if not callable(getter):
            continue
        try:
            return getter()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
    return None


def refit_exit_scene(window) -> bool:
    """Fit distance and target the way ``go_home`` does with no Home.

    Orientation is already the entry snapshot. ``fit_scene`` leaves
    orbit alone; the snapshot angles are written back so a loader
    that also writes them cannot steal the Exit look. A successful
    fit then raises distance to the live widget aspect so the
    solid is framed L/R and T/B after the editor pane has taken
    its space (#3284). That pose becomes Home so Home and later
    Runs agree (#3189). An assembly whose ``scene_bounds`` are
    missing, empty, or not finite stays restore-only (#3196).
    """
    from kenforma.ui.safe_camera import read_orientation, restore_orientation

    if _is_assembly_document(window) and not scene_bounds_valid(
            _read_scene_bounds(window)):
        return False
    viewport = getattr(window, '_viewport', None)
    camera = _camera_of(window)
    saved = read_orientation(camera)
    gl = _gl_of(window)
    ok = False
    if gl is not None and hasattr(gl, 'fit_scene'):
        try:
            ok = bool(gl.fit_scene())
        except (AttributeError, RuntimeError, ValueError):
            ok = False
    restore_orientation(camera, saved)
    if ok:
        _apply_exit_viewport_fit(window, camera)
        remember = getattr(viewport, 'remember_home_pose', None)
        if callable(remember):
            remember()
        _refresh_camera_views(window)
    return ok


def _apply_exit_viewport_fit(window, camera) -> bool:
    """Raise Exit distance to the post-editor widget aspect (#3284).

    ``fit_scene`` is ``span * margin`` and ignores width / height.
    After the snapshot orbit is back, this uses the GL widget's
    live pixels so a tall viewport (692×818 with the editor open)
    still frames the solid. No widget size, or unusable bounds,
    leaves the span-margin distance. No public API.
    """
    from kenforma.ui.gl.camera import frame_in_viewport

    size = _widget_size_px(_gl_of(window))
    bounds = _read_scene_bounds(window)
    if size is None or not scene_bounds_valid(bounds) or camera is None:
        return False
    lo, hi = bounds
    return frame_in_viewport(camera, lo, hi, size[0], size[1])


def _widget_size_px(gl):
    """Live widget pixels, or None. ``width`` / ``height`` may be methods."""
    if gl is None:
        return None
    raw_w = getattr(gl, 'width', None)
    raw_h = getattr(gl, 'height', None)
    try:
        w = float(raw_w() if callable(raw_w) else raw_w)
        h = float(raw_h() if callable(raw_h) else raw_h)
    except (TypeError, ValueError, AttributeError):
        return None
    if w <= 0.0 or h <= 0.0 or not math.isfinite(w) or not math.isfinite(h):
        return None
    return w, h


def session_owns_camera(session, current) -> bool:
    """True when Exit should put the pre-entry camera back.

    The session owns the eye only after Auto Normal To moved it,
    and only while the user has not orbited, panned or zoomed.
    A still-running entry tween is session-owned.
    """
    if session is None or not session.moved_camera:
        return False
    if session.user_adjusted:
        return False
    if session.anim is not None:
        return True
    if session.end_pose is None or current is None:
        return True
    return poses_equivalent(current, session.end_pose)


def _auto_off_should_refit(session, current, viewport) -> bool:
    """GPU N1: Auto off left the entry pose; a sitting solid still needs a fit.

    ``session_owns_camera`` is False when Auto did not move the eye.
    The live pose *is* the entry pose unless the user orbited.
    Comparing to the snapshot (not ``end_pose``, which is unset)
    keeps #2920: a user-adjusted Auto-off view is left alone.
    """
    if session is None or session.moved_camera or session.user_adjusted:
        return False
    if session.camera is None:
        return False
    if current is not None and not poses_equivalent(current, session.camera):
        return False
    return should_refit_exit(session, viewport)


def apply_look_pose(window, pose: CameraPose) -> bool:
    from kenforma.ui.qt_alive import qt_alive

    if not qt_alive(window) or pose is None:
        return False
    camera = _camera_of(window)
    if camera is None:
        return False
    ok = write_pose_with_up(camera, pose)
    _refresh_camera_views(window)
    return ok


def finish_entry_camera(window) -> None:
    """Jump the entry look to its end pose. Tests call this."""
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        return
    _stop_entry_anim(window)
    if session.end_pose is not None:
        apply_look_pose(window, session.end_pose)


def _stop_entry_anim(window) -> None:
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        return
    anim = session.anim
    session.anim = None
    if anim is None:
        return
    stop = getattr(anim, 'stop', None)
    if callable(stop):
        try:
            stop()
        except (AttributeError, RuntimeError, TypeError):
            pass
    for name in ('valueChanged', 'finished'):
        signal = getattr(anim, name, None)
        disconnect = getattr(signal, 'disconnect', None)
        if callable(disconnect):
            try:
                disconnect()
            except (TypeError, RuntimeError):
                pass


def reduce_motion_requested(window=None) -> bool:
    """True when the entry look must be instant (env or setting)."""
    import os

    raw = (os.environ.get('KENFORMA_REDUCE_MOTION') or '').strip().lower()
    if raw in ('1', 'true', 'yes', 'on'):
        return True
    getter = getattr(window, '_settings', None) if window is not None else None
    if callable(getter):
        try:
            value = getter().value('reduceMotion', False)
        except (AttributeError, RuntimeError, TypeError):
            value = False
        if value in (True, 1, '1', 'true', 'True', 'yes', 'on'):
            return True
    return False


def _view_angle_deg(start: CameraPose, end: CameraPose) -> float:
    from kenforma.ui.viewcube import view_direction

    a = view_direction(start.azimuth, start.elevation)
    b = view_direction(end.azimuth, end.elevation)
    cosine = max(-1.0, min(1.0, _dot(a, b)))
    return math.degrees(math.acos(cosine))


def _roll_delta_deg(start: CameraPose, end: CameraPose) -> float:
    """Unsigned shortest angle between the two poses' screen-ups."""
    a = _unit(_pose_up(start))
    b = _unit(_pose_up(end))
    if a is None or b is None:
        return 0.0
    cosine = max(-1.0, min(1.0, _dot(a, b)))
    return math.degrees(math.acos(cosine))


def _tween_span_deg(start: CameraPose, end: CameraPose) -> float:
    """View-direction angle or screen-up roll, whichever is larger."""
    return max(_view_angle_deg(start, end), abs(_roll_delta_deg(start, end)))


def _camera_left_tween_pose(current, last_applied) -> bool:
    """True when the live camera is not the last pose this tween wrote."""
    if current is None or last_applied is None:
        return False
    return not poses_equivalent(current, last_applied)


def _abort_entry_tween_if_user_moved(window, last_applied) -> bool:
    """Stop the entry tween when the user moved the camera. True if aborted."""
    current = read_pose(_camera_of(window))
    if not _camera_left_tween_pose(current, last_applied):
        return False
    session = getattr(window, '_sketch_entry_session', None)
    if session is not None:
        session.user_adjusted = True
    _stop_entry_anim(window)
    return True


def _start_camera_animation(window, start: CameraPose, end: CameraPose) -> None:
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        return
    _stop_entry_anim(window)
    session.end_pose = end
    if reduce_motion_requested(window) or _tween_span_deg(start, end) <= 1.0:
        session.anim = None
        apply_look_pose(window, end)
        return
    try:
        from PyQt6.QtCore import QEasingCurve, QVariantAnimation
    except ImportError:
        apply_look_pose(window, end)
        return

    apply_look_pose(window, start)
    last_applied = [read_pose(_camera_of(window)) or start]
    cancelled = [False]
    # Parent to the viewport when it is live. A window-parented tween
    # outlived close() on hardware quick 37162799603: pytestqt
    # processEvents fired lerp after teardown (same family as #3136).
    from kenforma.ui.qt_alive import live_qt, qt_alive

    viewport = live_qt(getattr(window, '_viewport', None))
    host = viewport if viewport is not None else (
        window if qt_alive(window) else None)
    anim = QVariantAnimation(host)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(int(ENTRY_ANIM_MS))
    try:
        anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
    except (AttributeError, TypeError):
        pass

    def lerp(t: float) -> None:
        if cancelled[0] or not qt_alive(window):
            return
        view = getattr(window, '_viewport', None)
        if view is not None and not qt_alive(view):
            return
        current = read_pose(_camera_of(window))
        if _camera_left_tween_pose(current, last_applied[0]):
            cancelled[0] = True
            _abort_entry_tween_if_user_moved(window, last_applied[0])
            return
        t = max(0.0, min(1.0, float(t)))
        pose = _lerp_pose(start, end, t)
        if pose is not None:
            apply_look_pose(window, pose)
            last_applied[0] = read_pose(_camera_of(window)) or pose

    def finished() -> None:
        if cancelled[0] or not qt_alive(window):
            return
        live = getattr(window, '_sketch_entry_session', None)
        if live is not None and getattr(live, 'user_adjusted', False):
            live.anim = None
            return
        if _abort_entry_tween_if_user_moved(window, last_applied[0]):
            return
        if live is not None:
            live.anim = None
        apply_look_pose(window, end)

    anim.valueChanged.connect(lerp)
    anim.finished.connect(finished)
    session.anim = anim
    anim.start()


def _lerp(a: float, b: float, t: float) -> float:
    return float(a) + (float(b) - float(a)) * t


def _lerp_angle(a: float, b: float, t: float) -> float:
    delta = (float(b) - float(a) + 180.0) % 360.0 - 180.0
    return (float(a) + delta * t) % 360.0


def _lerp_vec(a, b, t):
    if a is None and b is None:
        return None
    aa = _as_vec(a) or (0.0, 0.0, 0.0)
    bb = _as_vec(b) or (0.0, 0.0, 0.0)
    return (
        _lerp(aa[0], bb[0], t),
        _lerp(aa[1], bb[1], t),
        _lerp(aa[2], bb[2], t),
    )


def _pose_up(pose: CameraPose):
    """The screen up a pose shows: its roll, else the free-orbit up.

    A free orbit stores ``up`` None and derives the picture's up from
    azimuth and elevation (``OrbitCamera.derived_up``). Tweening from
    None as a zero vector would jump to the end roll on the first frame.
    """
    if pose.up is not None:
        return pose.up
    from kenforma.ui.viewcube import up_vector

    return up_vector(pose.azimuth, pose.elevation)


def _reject(vec, axis):
    dotted = _dot(vec, axis)
    return (
        vec[0] - dotted * axis[0],
        vec[1] - dotted * axis[1],
        vec[2] - dotted * axis[2],
    )


def _rotate_about(vec, axis, radians: float):
    axis_u = _unit(axis)
    parsed = _as_vec(vec)
    if axis_u is None or parsed is None:
        return vec
    cosine = math.cos(radians)
    sine = math.sin(radians)
    along = _dot(axis_u, parsed)
    crossed = _cross(axis_u, parsed)
    rotated = (
        parsed[0] * cosine + crossed[0] * sine + axis_u[0] * along * (1.0 - cosine),
        parsed[1] * cosine + crossed[1] * sine + axis_u[1] * along * (1.0 - cosine),
        parsed[2] * cosine + crossed[2] * sine + axis_u[2] * along * (1.0 - cosine),
    )
    return _unit(rotated) or parsed


def _up_on_view(up, view):
    """Unit screen-up in the plane perpendicular to ``view``."""
    hint = _unit(up)
    if hint is not None:
        projected = _unit(_reject(hint, view))
        if projected is not None:
            return projected
    for ref in ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)):
        crossed = _unit(_cross(view, ref))
        if crossed is not None:
            return crossed
    return None


def _tween_roll_up(start: CameraPose, end: CameraPose,
                   azimuth: float, elevation: float, t: float):
    """Screen-up at ``t``: shortest roll about the current view axis.

    View direction is tweened separately (azimuth / elevation). Up is
    never nlerped — a chord through nearly-opposite ups would pass near
    zero and flip the picture around t=0.5.
    """
    from kenforma.ui.viewcube import view_direction

    view = _unit(view_direction(azimuth, elevation))
    if view is None:
        return _unit(_pose_up(end))
    start_up = _up_on_view(_pose_up(start), view)
    end_up = _up_on_view(_pose_up(end), view)
    if start_up is None:
        return end_up
    if end_up is None:
        return start_up
    sine = _dot(_cross(start_up, end_up), view)
    cosine = max(-1.0, min(1.0, _dot(start_up, end_up)))
    return _rotate_about(start_up, view, math.atan2(sine, cosine) * t)


def _lerp_pose(start: CameraPose, end: CameraPose, t: float) -> CameraPose:
    if t <= 0.0:
        return start
    if t >= 1.0:
        return end
    azimuth = _lerp_angle(start.azimuth, end.azimuth, t)
    elevation = _lerp(start.elevation, end.elevation, t)
    up = None
    if start.up is not None or end.up is not None:
        up = _tween_roll_up(start, end, azimuth, elevation, t)
    return CameraPose(
        azimuth=azimuth,
        elevation=elevation,
        distance=_lerp(start.distance, end.distance, t),
        target=_lerp_vec(start.target, end.target, t) or end.target,
        up=up,
    )


def begin_entry(window, placed) -> None:
    """Snapshot once, isolate the scene, and animate the look."""
    if placed is None:
        return
    session = getattr(window, '_sketch_entry_session', None)
    camera = _camera_of(window)
    if session is None:
        window._sketch_entry_session = EntrySession(
            camera=read_pose(camera),
            visibility=_read_visibility(window),
            fitted_at_entry=_document_fitted(window),
        )
        session = window._sketch_entry_session
    _apply_entry_visibility(window, placed)
    if not auto_normal_to_enabled(window):
        _refresh_camera_views(window)
        return
    current = read_pose(camera)
    distance = float(current.distance) if current is not None else 0.35
    end = look_pose_for_plane(
        getattr(placed, 'frame', None), distance=distance)
    if end is None or current is None:
        if end is not None:
            session.moved_camera = True
            apply_look_pose(window, end)
        return
    session.end_pose = end
    session.moved_camera = True
    _start_camera_animation(window, current, end)


def look_normal_to(window, placed=None) -> bool:
    """Normal To: look at the sitting plane. No new snapshot."""
    viewport = getattr(window, '_viewport', None)
    sitting = placed or getattr(viewport, 'sketch_plane', None)
    if sitting is None:
        return False
    camera = _camera_of(window)
    current = read_pose(camera)
    distance = float(current.distance) if current is not None else 0.35
    end = look_pose_for_plane(
        getattr(sitting, 'frame', None), distance=distance)
    if end is None:
        return False
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        window._sketch_entry_session = EntrySession(
            camera=current,
            visibility=_read_visibility(window),
            end_pose=end,
            moved_camera=False,
            fitted_at_entry=_document_fitted(window),
        )
        _apply_entry_visibility(window, sitting)
    else:
        note_user_camera_adjust(session, current)
        session.end_pose = end
    if current is None:
        return apply_look_pose(window, end)
    _start_camera_animation(window, current, end)
    return True


def restore_entry(window) -> bool:
    """Put visibility back. Restore the camera only if Auto look is untouched.

    When a solid appeared while sitting on an unfitted document,
    restore the snapshot orientation and ``fit_scene`` the new
    solid. An already-fitted entry still gets the exact pose.
    Auto off with an unmoved eye uses the same refit (GPU N1).
    A user orbit / pan / zoom keeps the live view (#2920).
    After that, an edited sketch that landed off-screen is fitted
    so it stays visible; an already-on-screen sketch keeps the view.
    """
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        return False
    current = read_pose(_camera_of(window))
    viewport = getattr(window, '_viewport', None)
    restore_camera = session_owns_camera(session, current)
    auto_off_refit = _auto_off_should_refit(session, current, viewport)
    exit_box = getattr(session, 'exit_sketch_aabb', None)
    if exit_box is None:
        exit_box = sitting_sketch_aabb(window)
    _stop_entry_anim(window)
    window._sketch_entry_session = None
    if session.visibility is not None:
        _restore_visibility(window, session.visibility)
    else:
        apply_idle_sketch_visibility(window)
    if (restore_camera or auto_off_refit) and session.camera is not None:
        apply_look_pose(window, session.camera)
        if should_refit_exit(session, viewport):
            refit_exit_scene(window)
    keep_edited_sketch_in_view(window, exit_box)
    return True


def snapshot_exit_sketch_aabb(window) -> None:
    """Remember the sitting sketch AABB before Exit clears the plane."""
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        return
    box = sitting_sketch_aabb(window)
    if box is not None:
        session.exit_sketch_aabb = box


def sitting_sketch_aabb(window):
    """World AABB of the sketch being edited, or None."""
    viewport = _visibility_host(window)
    node = getattr(window, '_sitting_sketch_node', None)
    if node is not None:
        box = _feature_sketch_aabb(node)
        if box is not None:
            return box
    overlay = _overlay_of_window(window)
    if overlay is not None:
        finder = getattr(overlay, '_sitting_sketch_feature', None)
        feat = None
        if callable(finder):
            try:
                feat = finder()
            except (AttributeError, RuntimeError, TypeError):
                feat = None
        if feat is not None:
            box = _feature_sketch_aabb(feat)
            if box is not None:
                return box
        sketch = None
        getter = getattr(overlay, '_stroke_sketch', None)
        if callable(getter):
            try:
                sketch = getter()
            except (AttributeError, RuntimeError, TypeError):
                sketch = None
        frame = getattr(overlay, '_active_frame', None)
        placed = getattr(viewport, 'sketch_plane', None)
        if frame is None and placed is not None:
            frame = getattr(placed, 'frame', None)
        if sketch is not None and frame is not None:
            box = _sketch_frame_aabb(sketch, frame)
            if box is not None:
                return box
        entities = getattr(overlay, '_committed_entities', ()) or ()
        if entities and frame is not None:
            box = _overlay_entities_aabb(entities, frame)
            if box is not None:
                return box
    return None


def _overlay_of_window(window):
    viewport = _visibility_host(window)
    getter = getattr(viewport, '_sketch_overlay', None)
    if callable(getter):
        try:
            overlay = getter()
        except (AttributeError, RuntimeError, TypeError):
            overlay = None
        if overlay is not None:
            return overlay
    gl = getattr(viewport, '_gl_widget', None)
    return getattr(gl, '_overlay', None)


def _overlay_entities_aabb(entities, frame):
    us, vs = [], []
    for item in entities or ():
        for attr in ('start_uv', 'end_uv', 'center_uv', 'uv'):
            uv = getattr(item, attr, None)
            if uv is None:
                continue
            try:
                us.append(float(uv[0]))
                vs.append(float(uv[1]))
            except (TypeError, ValueError, IndexError):
                continue
        radius = getattr(item, 'radius', None)
        center = getattr(item, 'center_uv', None)
        if radius is None or center is None:
            continue
        try:
            r = float(radius)
            us += [float(center[0]) - r, float(center[0]) + r]
            vs += [float(center[1]) - r, float(center[1]) + r]
        except (TypeError, ValueError, IndexError):
            continue
    if not us or not vs:
        return None
    from kenforma.ui.sketch_draw import world_from_uv

    pts = (
        world_from_uv(frame, min(us), min(vs)),
        world_from_uv(frame, max(us), min(vs)),
        world_from_uv(frame, min(us), max(vs)),
        world_from_uv(frame, max(us), max(vs)),
    )
    try:
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        zs = [float(p[2]) for p in pts]
    except (TypeError, ValueError, IndexError):
        return None
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def sketch_aabb_on_screen(window, box) -> bool:
    """True when ``box`` intersects the widget, or we cannot tell."""
    usable = usable_aabb(box)
    camera = _camera_of(window)
    size = _widget_size_px(_gl_of(window))
    if usable is None or camera is None or size is None:
        return True
    lo, hi = usable
    from kenforma.ui.box_select import project_aabb

    try:
        pos = camera.position()
        target = camera.target
        fov = float(getattr(camera, 'fov', 45.0))
        up = camera.derived_up()
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return True
    rect = project_aabb(lo, hi, pos, target, fov, size[0], size[1], up)
    if rect is None:
        return False
    x0, y0, x1, y1 = rect
    width, height = size
    return x1 >= 0.0 and x0 <= width and y1 >= 0.0 and y0 <= height


def keep_edited_sketch_in_view(window, box) -> bool:
    """Fit when the edited sketch is off-screen; keep the view otherwise."""
    if box is None or sketch_aabb_on_screen(window, box):
        return False
    return _fit_edited_sketch(window, box)


def _fit_edited_sketch(window, box) -> bool:
    fit = getattr(window, '_fit_to_view', None)
    if callable(fit):
        fit()
        return True
    viewport = getattr(window, '_viewport', None)
    fitter = getattr(viewport, 'fit_view', None)
    if callable(fitter):
        try:
            return bool(fitter(box))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False
    gl = _gl_of(window)
    if gl is not None and hasattr(gl, 'fit_bounds') and usable_aabb(box):
        try:
            lo, hi = usable_aabb(box)
            return bool(gl.fit_bounds(lo, hi))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False
    if gl is not None and hasattr(gl, 'fit_scene'):
        try:
            return bool(gl.fit_scene())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False
    return False


def reapply_isolation(window, placed=None) -> bool:
    """Re-apply entry hide/dim/ghost after a mid-sketch rerun."""
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        return False
    viewport = getattr(window, '_viewport', None)
    sitting = placed or getattr(viewport, 'sketch_plane', None)
    if sitting is None:
        return False
    _apply_entry_visibility(window, sitting)
    return True


def discard_entry(window) -> bool:
    """Drop the snapshot without restoring. New / Open use this."""
    session = getattr(window, '_sketch_entry_session', None)
    if session is None:
        return False
    _stop_entry_anim(window)
    window._sketch_entry_session = None
    return True
