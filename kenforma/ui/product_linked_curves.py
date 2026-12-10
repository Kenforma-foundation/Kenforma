"""
kenforma.ui.product_linked_curves
=================================
Ctrl+K Intersection Curve… / Silhouette Entities… / Face Curves… —
typed forms over the shipped ``Sketch.intersection_curve`` /
``Sketch.silhouette`` / ``Sketch.face_curves`` API (no API change).

Three commands share one backend. The destination is the open *used*
sketch only (Edit Sketch / ``_sitting_feature_pin``). An idle sketch
cannot hold linked curves: the runner's idle build has no part. The
source is one body made before that sketch. A picked face seeds its
body stem (``Boss.top`` → ``Boss``). Face Curves takes one named face
of such a body instead, seeded from the picked face itself, plus two
isoline counts. Preview is the kernel's own
``resolve_linked_curves`` count, read-only. OK writes one line through
the sitting-sketch source path after a cache-off rerun preflight.

Qt-free: discovery and ``bind_*`` import no dialog and build no widget.
"""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.product_delete_feature import _verify_edited_source
from kenforma.ui.product_extrude_conditions import (
    current_source, window_is_assembly,
)
from kenforma.ui.sketch_emit import apply_linked_curve

FACE_CURVES = 'face_curves'
KINDS = ('intersection_curve', 'silhouette', FACE_CURVES)
KEY_INTERSECTION = 'sketch_intersection_curve'
KEY_SILHOUETTE = 'sketch_silhouette'
KEY_FACE_CURVES = 'sketch_face_curves'
TITLE_INTERSECTION = 'Intersection Curve…'
TITLE_SILHOUETTE = 'Silhouette Entities…'
TITLE_FACE_CURVES = 'Face Curves…'
TITLES = {
    'intersection_curve': TITLE_INTERSECTION,
    'silhouette': TITLE_SILHOUETTE,
    FACE_CURVES: TITLE_FACE_CURVES,
}
KEYWORDS_INTERSECTION = (
    'intersection curve', 'intersection', 'section curve',
    'linked curve', 'project intersection',
)
KEYWORDS_SILHOUETTE = (
    'silhouette', 'silhouette entities', 'outline', 'linked silhouette',
    'projected outline',
)
KEYWORDS_FACE_CURVES = (
    'face curves', 'iso curves', 'isoparametric', 'uv curves',
    'mesh curves', 'direction 1', 'direction 2', 'mesh',
)
KEYWORDS = {
    'intersection_curve': KEYWORDS_INTERSECTION,
    'silhouette': KEYWORDS_SILHOUETTE,
    FACE_CURVES: KEYWORDS_FACE_CURVES,
}
OBJECT_NAME_INTERSECTION = 'KenformaIntersectionCurveDialog'
OBJECT_NAME_SILHOUETTE = 'KenformaSilhouetteDialog'
OBJECT_NAME_FACE_CURVES = 'KenformaFaceCurvesDialog'
OBJECT_NAMES = {
    'intersection_curve': OBJECT_NAME_INTERSECTION,
    'silhouette': OBJECT_NAME_SILHOUETTE,
    FACE_CURVES: OBJECT_NAME_FACE_CURVES,
}
OK_TOOLTIP_INTERSECTION = 'Add the intersection curves to the open sketch.'
OK_TOOLTIP_SILHOUETTE = 'Add the silhouette entities to the open sketch.'
OK_TOOLTIP_FACE_CURVES = 'Add the face curves to the open sketch.'
OK_TOOLTIPS = {
    'intersection_curve': OK_TOOLTIP_INTERSECTION,
    'silhouette': OK_TOOLTIP_SILHOUETTE,
    FACE_CURVES: OK_TOOLTIP_FACE_CURVES,
}
SOURCE_LABEL = 'Source body'
SOURCE_FACE_LABEL = 'Source face'
SOURCE_LABELS = {
    'intersection_curve': SOURCE_LABEL,
    'silhouette': SOURCE_LABEL,
    FACE_CURVES: SOURCE_FACE_LABEL,
}
# Face Curves counts (UXC D3 ruling): the face's own U / V, never
# "Direction 1 / 2". Cap 50 is UI-only (the spin box clamps).
U_LABEL = 'Curves along &U'
V_LABEL = 'Curves along &V'
U_TOOLTIP = (
    "Evenly spaced curves of constant V, running along the face's U "
    'direction.')
V_TOOLTIP = (
    "Evenly spaced curves of constant U, running along the face's V "
    'direction.')
COUNT_MIN = 0
COUNT_MAX = 50
COUNT_DEFAULT = 1

NO_SKETCH = 'Open a sketch first.'
ASSEMBLY_REFUSAL = (
    'Intersection Curve and Silhouette Entities draw in a part sketch.')
NOT_USED = (
    'Intersection Curve and Silhouette Entities need a sketch that a '
    'feature uses.')
NEED_BODY = (
    'This sketch has no body made before it. Make a solid first, '
    'then run this command again.')
ALL_SUPPRESSED = (
    'Every body made before this sketch is suppressed. '
    'Unsuppress one, then run this command again.')
FACE_ASSEMBLY_REFUSAL = 'Face Curves draws in a part sketch.'
FACE_NOT_USED = 'Face Curves needs a sketch that a feature uses.'
NOT_CHANGED = 'The sketch was not changed.'
NOT_LISTED = (
    "'{ident}' is not a body made before this sketch. Pick a source "
    'body from the list.')
FACE_NOT_LISTED = (
    "'{ident}' is not a face of a body made before this sketch. Pick a "
    'source face from the list.')
NEED_COUNT = 'Set at least one count above 0.'
WILL_ADD_SOME = (
    "Adds {n} of {asked} curves that follow '{ident}' when it changes.")
DROPPED_ONE = '1 is edge-on to this sketch plane or lands on another curve.'
DROPPED_MANY = (
    '{n} are edge-on to this sketch plane or land on another curve.')
NONE_SHOW_ONE = (
    'The curve would not show: it is edge-on to this sketch plane. '
    'Pick another face or a sketch plane that faces it.')
NONE_SHOW_MANY = (
    'None of the {n} curves would show: they are edge-on to this sketch '
    'plane. Pick another face or a sketch plane that faces it.')
WILL_ADD_ONE = "Adds 1 curve that follows '{ident}' when it changes."
WILL_ADD_MANY = "Adds {n} curves that follow '{ident}' when it changes."
MISSING = "'{ident}' is missing."
CYCLE = "'{ident}' is made from this sketch."
ORDER = "'{ident}' is made after this sketch."
SUPPRESSED = "'{ident}' is suppressed. Unsuppress it to use it here."
NO_INTERSECTION = "'{ident}' does not cross this sketch plane."
NO_SILHOUETTE = "'{ident}' has no outline on this sketch plane."
OCC_REQUIRED_PLAIN = (
    'Intersection Curve and Silhouette Entities need Open CASCADE.')
FACE_OCC_REQUIRED_PLAIN = 'Face Curves needs Open CASCADE.'
NO_CURVES = "'{ident}' gives no curves on this sketch plane."
FAILED = "Could not make curves from '{ident}'."
REBUILD_FAILED = (
    'The sketch was not changed: {error}. Nothing was written.')
_EXEC_PREFIX = 'Execution error: '
_ZWSP = '\u200b'

_SKIP_KINDS = frozenset((
    'sketch', 'wrapped_section', 'helix', 'polyline_path',
    'sketch_3d', 'reference_axis', 'reference_point',
    'coordinate_system', 'derived_sketch',
))


def strip_zwsp(text: str) -> str:
    return (text or '').replace(_ZWSP, '')


def wrap_note_breaks(text: str) -> str:
    return strip_zwsp(text or '')


def not_listed(ident: str) -> str:
    return NOT_LISTED.format(ident=str(ident or '').strip() or 'that pick')


def will_add(n: int, ident: str) -> str:
    name = str(ident or '').strip() or 'that body'
    if int(n) == 1:
        return WILL_ADD_ONE.format(ident=name)
    return WILL_ADD_MANY.format(n=int(n), ident=name)


def face_will_add(n: int, asked: int, ident: str) -> str:
    """Lead with the ratio when projection dropped curves (UXC D5).

    ``asked`` is ``u + v``. A trimmed isoline can split into more than
    one curve, so ``n >= asked`` is the plain count note.
    """
    n, asked = int(n), int(asked)
    if n >= asked:
        return will_add(n, ident)
    name = str(ident or '').strip() or 'that face'
    dropped = asked - n
    tail = (DROPPED_ONE if dropped == 1
            else DROPPED_MANY.format(n=dropped))
    return WILL_ADD_SOME.format(n=n, asked=asked, ident=name) + ' ' + tail


def none_would_show(asked: int) -> str:
    """Every asked curve dropped (UXC HIGH): OK stays off."""
    if int(asked) == 1:
        return NONE_SHOW_ONE
    return NONE_SHOW_MANY.format(n=int(asked))


def _strip_exec(text: str) -> str:
    raw = (text or '').strip() or 'rebuild failed'
    if raw.startswith(_EXEC_PREFIX):
        raw = raw[len(_EXEC_PREFIX):].lstrip()
    return raw.rstrip('.') or 'rebuild failed'


def rebuild_failed_message(error: str) -> str:
    return REBUILD_FAILED.format(error=_strip_exec(error))


def plain_error_text(exc, ident: str = '', kind: str = '') -> str:
    """Map a kernel linked-curve refusal to plain copy. No kernel prefix."""
    name = str(ident or '').strip()
    code = str(getattr(exc, 'code', '') or '')
    message = str(exc or '')
    if not name:
        name = 'that body'
    if code == 'missing_source':
        return MISSING.format(ident=name)
    if code == 'cycle':
        return CYCLE.format(ident=name)
    if code == 'order':
        return ORDER.format(ident=name)
    if code == 'suppressed':
        return SUPPRESSED.format(ident=name)
    if code == 'occ_required' or 'pythonocc-core' in message:
        if kind == FACE_CURVES:
            return FACE_OCC_REQUIRED_PLAIN
        return OCC_REQUIRED_PLAIN
    if code in ('empty', 'hlr_empty'):
        if kind == 'silhouette' or 'silhouette' in message:
            return NO_SILHOUETTE.format(ident=name)
        return NO_INTERSECTION.format(ident=name)
    if code in ('section_failed', 'walk_failed', 'degenerate', 'no_plane'):
        return FAILED.format(ident=name)
    if 'does not intersect' in message:
        return NO_INTERSECTION.format(ident=name)
    if 'no silhouette' in message or 'HLR produced no outline' in message:
        return NO_SILHOUETTE.format(ident=name)
    return FAILED.format(ident=name)


def refusal_strings() -> tuple:
    """Every note either form can show (for the note-clip pins)."""
    ident = 'Pad'
    return (
        NO_SKETCH,
        ASSEMBLY_REFUSAL,
        NOT_USED,
        NEED_BODY,
        ALL_SUPPRESSED,
        NOT_CHANGED,
        not_listed('Later.top'),
        will_add(1, ident),
        will_add(4, ident),
        NO_CURVES.format(ident=ident),
        MISSING.format(ident=ident),
        CYCLE.format(ident=ident),
        ORDER.format(ident=ident),
        SUPPRESSED.format(ident=ident),
        NO_INTERSECTION.format(ident='Boss'),
        NO_SILHOUETTE.format(ident=ident),
        OCC_REQUIRED_PLAIN,
        FAILED.format(ident=ident),
        rebuild_failed_message('Execution error: boom'),
        FACE_ASSEMBLY_REFUSAL,
        FACE_NOT_USED,
        FACE_OCC_REQUIRED_PLAIN,
        face_not_listed('Later.top'),
        NEED_COUNT,
        face_will_add(1, 4, 'Body.lateral'),
        face_will_add(2, 4, 'Pad.top'),
        face_will_add(5, 3, 'Pad.top'),
        none_would_show(1),
        none_would_show(2),
        MISSING.format(ident='Pad.top'),
    )


def current_part(window):
    return getattr(window, '_last_part', None) if window is not None else None


def sitting_sketch_node(window):
    if window is None:
        return None
    getter = getattr(window, '_sitting_feature_pin', None)
    if callable(getter):
        pin = getter()
        if pin is not None:
            return pin
    return getattr(getattr(window, '_viewport', None), '_sitting_feature', None)


def sitting_live_sketch(window):
    if window is None:
        return None
    getter = getattr(window, '_sitting_live_sketch', None)
    if callable(getter):
        return getter()
    node = sitting_sketch_node(window)
    return (getattr(node, 'params', None) or {}).get('sketch')


def _sketch_is_used(part, node) -> bool:
    if part is None or node is None:
        return False
    name = str(getattr(node, 'name', '') or '')
    params = getattr(node, 'params', None) or {}
    function = str(params.get('function') or '')
    sketch = params.get('sketch')
    tokens = {item for item in (name, function) if item}
    for other in getattr(part, 'features', ()) or ():
        if other is node:
            continue
        held = getattr(other, 'params', None) or {}
        for value in held.values():
            if value is sketch:
                return True
            if value in tokens:
                return True
            if getattr(value, 'name', None) in tokens:
                return True
    return False


def sketch_disabled_reason(window, kind: str = '') -> str:
    """Shared gates. Face Curves names itself (design D1); the two
    older commands keep their shared copy."""
    face = kind == FACE_CURVES
    if window is None or window_is_assembly(window):
        return FACE_ASSEMBLY_REFUSAL if face else ASSEMBLY_REFUSAL
    viewport = getattr(window, '_viewport', None)
    if getattr(viewport, 'sketch_plane', None) is None:
        return NO_SKETCH
    node = sitting_sketch_node(window)
    if node is None or not _sketch_is_used(current_part(window), node):
        return FACE_NOT_USED if face else NOT_USED
    return ''


def sketch_command_enabled(window, kind: str = '') -> bool:
    return sketch_disabled_reason(window, kind) == ''


def face_disabled_reason(window) -> str:
    return sketch_disabled_reason(window, FACE_CURVES)


def face_command_enabled(window) -> bool:
    return sketch_command_enabled(window, FACE_CURVES)


def _earlier_body_nodes(window) -> tuple:
    """Body features made before the sitting sketch, including suppressed."""
    part = current_part(window)
    pin = sitting_sketch_node(window)
    if part is None or pin is None:
        return ()
    nodes = []
    for node in getattr(part, 'features', ()) or getattr(part, '_features', ()) or ():
        if node is pin:
            break
        kind = str(getattr(node, 'kind', '') or '')
        if kind in _SKIP_KINDS:
            continue
        name = str(getattr(node, 'name', '') or '').strip()
        if not name:
            continue
        nodes.append(node)
    return tuple(nodes)


def source_rows(window) -> tuple:
    """``(label, name)`` for unsuppressed bodies made before the sitting sketch."""
    rows = []
    for node in _earlier_body_nodes(window):
        if getattr(node, 'suppressed', False):
            continue
        name = str(getattr(node, 'name', '') or '').strip()
        rows.append((name, name))
    return tuple(rows)


def face_rows(window) -> tuple:
    """``(label, ident)`` for active named faces of the listed bodies.

    Same earlier-body rule as :func:`source_rows`; the identifier is
    both label and value (``'Pad.top'``).
    """
    bodies = {value for _label, value in source_rows(window)}
    part = current_part(window)
    getter = getattr(part, 'named_faces', None)
    if not bodies or not callable(getter):
        return ()
    try:
        faces = tuple(getter() or ())
    except Exception:
        return ()
    rows = []
    for face in faces:
        ident = str(getattr(face, 'identifier', '') or '').strip()
        if '.' in ident and body_stem(ident) in bodies:
            rows.append((ident, ident))
    return tuple(rows)


def rows_for(window, kind: str) -> tuple:
    if kind == FACE_CURVES:
        return face_rows(window)
    return source_rows(window)


def face_not_listed(ident: str) -> str:
    return FACE_NOT_LISTED.format(
        ident=str(ident or '').strip() or 'that pick')


def unknown_face_note(window, ident: str) -> str:
    """Plain refusal for a live face pick that is not a listed row."""
    stem = body_stem(ident)
    for node in _earlier_body_nodes(window):
        if str(getattr(node, 'name', '') or '') != stem:
            continue
        if getattr(node, 'suppressed', False):
            return SUPPRESSED.format(ident=stem)
        break
    return face_not_listed(ident)


def unknown_pick_note(window, ident: str) -> str:
    """Plain refusal for a live pick that is not in ``source_rows``.

    A suppressed earlier body is not 'not listed': it was made before
    this sketch and is only suppressed.
    """
    stem = body_stem(ident)
    for node in _earlier_body_nodes(window):
        if str(getattr(node, 'name', '') or '') != stem:
            continue
        if getattr(node, 'suppressed', False):
            return SUPPRESSED.format(ident=stem)
        break
    return not_listed(ident)


def empty_source_note(window) -> str:
    """Empty combo: no earlier body, or every earlier body is suppressed."""
    nodes = _earlier_body_nodes(window)
    if nodes and all(getattr(node, 'suppressed', False) for node in nodes):
        return ALL_SUPPRESSED
    return NEED_BODY


def body_stem(ident: str) -> str:
    text = str(ident or '').strip()
    if not text:
        return ''
    return text.split('.', 1)[0]


def _face_ident(key) -> str:
    if key is None:
        return ''
    if isinstance(key, (tuple, list)) and len(key) >= 2:
        return str(key[1] or '').strip()
    ident = getattr(key, 'identifier', None)
    if ident:
        return str(ident).strip()
    return str(key or '').strip()


def _selection_idents(window) -> tuple:
    """Live 3D faces from ``window.selection``, oldest first, latest last."""
    if window is None:
        return ()
    sel = getattr(window, 'selection', None)
    if sel is None or isinstance(sel, (str, bytes)):
        return ()
    idents = []
    try:
        for key in sel:
            ident = _face_ident(key)
            if ident:
                idents.append(ident)
    except TypeError:
        return ()
    latest = getattr(sel, 'latest', None)
    if callable(latest):
        try:
            latest = latest()
        except TypeError:
            latest = None
    ident = _face_ident(latest)
    if ident:
        idents = [item for item in idents if item != ident] + [ident]
    return tuple(idents)


def seed_source(window, rows) -> tuple:
    """``(listed_name, unknown_ident)`` from the live selection.

    A pick whose body is listed seeds that row, including a non-first
    body. A live pick whose body is not listed is returned as unknown
    so the form can refuse instead of silently keeping the first row.
    """
    listed = {value for _label, value in (rows or ())}
    chosen = ''
    unknown = ''
    for ident in _selection_idents(window):
        stem = body_stem(ident)
        if stem in listed:
            chosen, unknown = stem, ''
        elif stem or ident:
            chosen, unknown = '', stem or ident
    return chosen, unknown


def seed_face(window, rows) -> tuple:
    """``(listed_face, unknown_face)`` from the live selection.

    The picked face itself seeds (not its body stem), including a
    non-first row. A picked body or feature with no face seeds nothing.
    """
    listed = {value for _label, value in (rows or ())}
    chosen = ''
    unknown = ''
    for ident in _selection_idents(window):
        if '.' not in ident:
            continue
        if ident in listed:
            chosen, unknown = ident, ''
        else:
            chosen, unknown = '', ident
    return chosen, unknown


def seed_for(window, kind: str, rows) -> tuple:
    if kind == FACE_CURVES:
        return seed_face(window, rows)
    return seed_source(window, rows)


def preview_curves(part, kind, ident, sketch):
    """``(curves, '')`` or ``(None, plain refusal)``. Read-only kernel call.

    Zero curves is ``((), NO_CURVES)``. One resolve feeds both the
    count note and the viewport ghost.
    """
    name = str(ident or '').strip()
    if not name:
        return None, NEED_BODY
    from kenforma.sketch._linked import LinkedError, resolve_linked_curves
    try:
        curves = tuple(resolve_linked_curves(part, kind, name, {}, sketch) or ())
    except LinkedError as exc:
        return None, plain_error_text(exc, name, kind)
    except Exception as exc:
        return None, plain_error_text(exc, name, kind)
    if not curves:
        return (), NO_CURVES.format(ident=name)
    return curves, ''


def preview_face_curves(part, ident, sketch, u: int, v: int):
    """``((along_u, along_v, merged), '')`` or ``(None, plain note)``.

    Two read-only resolves, ``(u, 0)`` and ``(0, v)``, so the ghost can
    emphasise one direction (UXC D3). ``merged`` is the kernel's own
    dedup over both, which is what ``sk.face_curves(ident, u=u, v=v)``
    adds. A direction whose curves all drop raises ``empty`` in the
    kernel and is ``()`` here; both empty is :func:`none_would_show`.
    """
    name = str(ident or '').strip()
    if not name:
        return None, NEED_BODY
    u, v = int(u or 0), int(v or 0)
    if u <= 0 and v <= 0:
        return None, NEED_COUNT
    from kenforma.sketch._linked import (
        LinkedError, _dedup_curves, resolve_linked_curves,
    )

    def one(params):
        try:
            return tuple(resolve_linked_curves(
                part, FACE_CURVES, name, params, sketch) or ()), ''
        except LinkedError as exc:
            if str(getattr(exc, 'code', '') or '') == 'empty':
                return (), ''
            return None, plain_error_text(exc, name, FACE_CURVES)
        except Exception as exc:
            return None, plain_error_text(exc, name, FACE_CURVES)

    along_u, err = one({'u': u, 'v': 0}) if u else ((), '')
    if along_u is None:
        return None, err
    along_v, err = one({'u': 0, 'v': v}) if v else ((), '')
    if along_v is None:
        return None, err
    merged = tuple(_dedup_curves(tuple(along_u) + tuple(along_v)) or ())
    if not merged:
        return (along_u, along_v, ()), none_would_show(u + v)
    return (along_u, along_v, merged), ''


def face_note(found, err, ident, u: int, v: int) -> tuple:
    """``(note, informational)`` for a :func:`preview_face_curves` result."""
    if err:
        return err, False
    merged = tuple(found[2]) if found else ()
    if not merged:
        return none_would_show(int(u) + int(v)), False
    return face_will_add(len(merged), int(u) + int(v), ident), True


def preview_count(part, kind, ident, sketch):
    """``(n, '')`` or ``(None, plain refusal)``. Read-only kernel call."""
    curves, note = preview_curves(part, kind, ident, sketch)
    if curves is None:
        return None, note
    if not curves:
        return 0, note
    return len(curves), ''


def _bspline_samples(curve) -> list:
    from kenforma.sketch import Sketch
    from kenforma.sketch._linked import _mint_bspline

    scratch = Sketch()
    entity = _mint_bspline(scratch, curve, 'ghost')
    return [(float(u), float(v)) for u, v in entity.evaluate()]


def linked_preview_chains(curves) -> tuple:
    """UV polylines (SI metres) of resolved linked curves, for the ghost.

    Same samplers the overlay uses for a committed line, arc, circle,
    ellipse, spline or polyline. A curve that cannot be sampled is
    skipped, never raised.
    """
    import math

    from kenforma.ui.sketch_draw import arc_polyline, ellipse_polyline

    chains = []
    for curve in tuple(curves or ()):
        kind = str(getattr(curve, 'kind', '') or '')
        try:
            if kind == 'line':
                pts = [tuple(curve.start), tuple(curve.end)]
            elif kind == 'arc':
                pts = arc_polyline(
                    tuple(curve.center), float(curve.radius),
                    float(curve.start_angle), float(curve.sweep))
            elif kind == 'circle':
                pts = arc_polyline(
                    tuple(curve.center), float(curve.radius),
                    0.0, 2.0 * math.pi)
            elif kind == 'ellipse':
                pts = ellipse_polyline(
                    tuple(curve.center), float(curve.major),
                    float(curve.minor), float(curve.angle))
            elif kind == 'bspline':
                pts = _bspline_samples(curve)
            else:
                pts = [tuple(p) for p in tuple(curve.points_si or ())]
                if pts and bool(getattr(curve, 'closed', False)):
                    pts.append(pts[0])
            chain = tuple((float(p[0]), float(p[1])) for p in pts)
        except (AttributeError, TypeError, ValueError, IndexError):
            continue
        if len(chain) >= 2:
            chains.append(chain)
    return tuple(chains)


def _first_error(result) -> str:
    for item in list(getattr(result, 'errors', None) or ()):
        text = str(item).strip() if item is not None else ''
        if text:
            return text
    return ''


def _file_path_of(window) -> str:
    path = getattr(window, '_file_path', None)
    if path is None:
        return '<unsaved>'
    return str(path)


def apply_linked_to_window(window, kind, ident, *, preview=None,
                           params=None) -> 'object':
    """Emit one linked-curve line after a cache-off rerun preflight.

    ``preview`` is the dialog's own ``(n, note)`` for this ``ident``; when
    given, the kernel resolve is not run a second time.
    """
    reason = sketch_disabled_reason(window, kind)
    if reason:
        return Refusal(reason)
    name = str(ident or '').strip()
    if not name:
        return Refusal(NEED_BODY)
    counts = None
    if kind == FACE_CURVES:
        given = dict(params or {})
        counts = {'u': int(given.get('u', COUNT_DEFAULT) or 0),
                  'v': int(given.get('v', COUNT_DEFAULT) or 0)}
        if counts['u'] <= 0 and counts['v'] <= 0:
            return Refusal(NEED_COUNT)
    if preview is None and counts is not None:
        found, err = preview_face_curves(
            current_part(window), name, sitting_live_sketch(window),
            counts['u'], counts['v'])
        preview = (None, err) if found is None else (len(found[2]), err)
    elif preview is None:
        preview = preview_count(
            current_part(window), kind, name, sitting_live_sketch(window))
    n, note = preview
    if note:
        return Refusal(note)
    if n is None or int(n) <= 0:
        if counts is not None:
            return Refusal(none_would_show(counts['u'] + counts['v']))
        return Refusal(NO_CURVES.format(ident=name))
    source = current_source(window)
    placed = getattr(getattr(window, '_viewport', None), 'sketch_plane', None)
    edit = apply_linked_curve(source, placed, kind, name, params=counts)
    if isinstance(edit, Refusal):
        return edit
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=False)
    except Exception as exc:
        return Refusal(rebuild_failed_message(str(exc)))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return Refusal(rebuild_failed_message(error))
    window._apply_text_source_edit(edit)
    if current_source(window) != edit.text:
        return Refusal(NOT_CHANGED)
    return edit


def bind_intersection(window):
    def _run():
        from kenforma.ui.product_linked_curves_dialog import open_linked
        return open_linked(window, 'intersection_curve')
    return _run


def bind_silhouette(window):
    def _run():
        from kenforma.ui.product_linked_curves_dialog import open_linked
        return open_linked(window, 'silhouette')
    return _run


def bind_face_curves(window):
    def _run():
        from kenforma.ui.product_linked_curves_dialog import open_linked
        return open_linked(window, FACE_CURVES)
    return _run
