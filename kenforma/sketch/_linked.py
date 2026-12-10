"""
kenforma.sketch._linked
=======================
Linked sketch entities from model geometry (SW 2026 28.15.6–28.15.8).

``sk.intersection_curve(face_or_body)``, ``sk.silhouette(body)`` and
``sk.face_curves(face, u=n, v=m)`` write sketch curves that keep a
source identifier. On rebuild they re-derive from the current model
by stable ``link_id``. A missing or illegal source raises
:class:`LinkedError` and leaves every linked sketch unchanged.

``Sketch.to_dict`` writes ``linked_format`` only when a linked entity
exists. Old dumps omit that key and load unchanged. A reader that
sees ``linked_format`` greater than :data:`SKETCH_LINKED_FORMAT`
refuses. Missing is format 0.
"""

from __future__ import annotations

import math
import weakref
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from kenforma.sketch._trim import POINT_MATCH_M, _MIN_SWEEP_RAD
from kenforma.units import Q_, meter, radian


#: Written on :meth:`kenforma.sketch.Sketch.to_dict` only when the
#: dump carries a linked curve. Missing is the pre-link form.
SKETCH_LINKED_FORMAT = 1

INTERSECTION = 'intersection_curve'
SILHOUETTE = 'silhouette'
FACE_CURVES = 'face_curves'

LINKED_SOURCE_MISSING = "Cannot {op} '{ident}': the source is missing."
LINKED_CYCLE = (
    "Cannot {op} '{ident}': that source is produced by this sketch."
)
LINKED_ORDER = (
    "Cannot {op} '{ident}': that source is defined after this sketch."
)
LINKED_SUPPRESSED = "Cannot {op} '{ident}': the source is suppressed."
NO_INTERSECTION = (
    'sk.intersection_curve: {ident!r} does not intersect the sketch plane.'
)
SECTION_FAILED = 'sk.intersection_curve: section of {ident!r} failed.'
NO_SILHOUETTE = (
    'sk.silhouette: {ident!r} has no silhouette on this sketch plane.'
)
HLR_EMPTY = 'sk.silhouette: HLR produced no outline for {ident!r}.'
WALK_FAILED = 'sk.silhouette: outline walk of {ident!r} failed.'
CONSTRAINED_RELINK = (
    "Cannot {op} '{ident}': rebuild would drop, retarget or change "
    'the kind of a constrained linked curve.'
)
NO_FACE_CURVES = 'sk.face_curves: {ident!r} produced no curves.'
BAD_UV = 'sk.face_curves: u and v must be integers ≥ 0.'
DEGENERATE = 'sk.{op}: a derived curve was degenerate.'
OCC_REQUIRED = 'pythonocc-core is required for linked sketch curves.'
FORMAT_UNSUPPORTED = (
    'this reader is linked_format {have}; the file requires linked_format {needed}.'
)
FORMAT_NOT_INT = 'linked_format {raw!r} is not an integer.'
FORMAT_NON_POSITIVE = 'linked_format {raw!r} must be a positive integer.'
FORMAT_LINK_FIELDS = 'link fields require linked_format 1.'
FORMAT_EMPTY = 'linked_format 1 requires at least one linked entity.'

_MM = 1.0e3
_TWO_PI = 2.0 * math.pi
_AXIS_ALIGN = 1.0 - 1.0e-8
_WIRE_TOL_MM = 1.0e-2
_COLLINEAR_M = 1.0e-7
_CIRCLE_FIT_M = 1.0e-5
_SEED_MATCH_MM = 1.0e-4
_SEED_CONTAIN_MM = 1.0e-3
_SEED_SPAN_RATIO = 1.05
# A join (boss) extrude fuses into the body it touches: its seed is
# still all there inside the live solid, so it is not another body.
_SEED_INSIDE_REL = 1.0e-6
# A joined body whose faces a later cut reminted is the one solid
# holding more than this share of its seed's volume, plus the
# _SEED_INSIDE_REL margin so an exact half on float noise is not a
# majority (#4319 K4, #4339).
_SEED_MAJORITY = 0.5
_MERGE_LINE_M = _WIRE_TOL_MM / _MM
_UTURN_RAD = 1.0e-3
_BIND_TIE_REL = 1.0e-2
_BIND_TIE_ABS = 1.0e-18
_BIND_MAX_DIST = 1.0


class LinkedError(ValueError):
    """A linked curve could not be created or re-derived."""

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class LinkedPolyline:
    """One linked stroke in sketch UV, SI metres (stub / dump form)."""

    points_si: tuple
    closed: bool = False


@dataclass(frozen=True)
class LinkedCurve:
    """Exact linked geometry in sketch UV, SI metres."""

    kind: str
    start: tuple = ()
    end: tuple = ()
    center: tuple = ()
    radius: float = 0.0
    start_angle: float = 0.0
    sweep: float = 0.0
    poles: tuple = ()
    knots: tuple = ()
    multiplicities: tuple = ()
    degree: int = 0
    periodic: bool = False
    closed: bool = False
    points_si: tuple = ()
    major: float = 0.0
    minor: float = 0.0
    angle: float = 0.0


@dataclass(frozen=True)
class LinkedSource:
    """A model face or body the kernel can section, in SI metres.

    Tests construct these without OCC. A named face or feature is
    reduced to the same fields when a bound curve is available.
    """

    kind: str
    identifier: str
    curves: tuple = ()
    params: dict = field(default_factory=dict)


def make_link_id(kind: str, ident: str, index: int, params=None) -> str:
    extra = ''
    if params:
        extra = ':' + ','.join(
            f'{key}={params[key]}' for key in sorted(params))
    return f'{kind}:{ident}:{int(index)}{extra}'


def link_fields(entity) -> dict:
    """Optional linked-curve keys. Empty when the entity is not linked."""
    kind = getattr(entity, 'link_kind', None)
    source = getattr(entity, 'link_source', None)
    if not kind or not source:
        return {}
    rec = {
        'link_kind': str(kind),
        'link_source': str(source),
        'link_index': int(getattr(entity, 'link_index', 0) or 0),
        'link_id': str(
            getattr(entity, 'link_id', None)
            or make_link_id(
                kind, source,
                getattr(entity, 'link_index', 0),
                getattr(entity, 'link_params', None),
            )
        ),
    }
    params = getattr(entity, 'link_params', None) or {}
    if params:
        rec['link_params'] = dict(params)
    return rec


def mark_linked(entity, kind: str, identifier: str, index: int,
                params=None, *, keep_id=False) -> None:
    previous = getattr(entity, 'link_id', None)
    entity.link_kind = str(kind)
    entity.link_source = str(identifier)
    entity.link_index = int(index)
    entity.link_params = dict(params or {})
    if keep_id and previous:
        entity.link_id = previous
    else:
        entity.link_id = make_link_id(kind, identifier, index, params)


def apply_link_fields(entity, payload) -> None:
    if not isinstance(payload, dict):
        return
    kind = payload.get('link_kind')
    source = payload.get('link_source')
    if kind and source:
        mark_linked(
            entity, kind, source,
            payload.get('link_index', 0),
            payload.get('link_params'),
        )
        if payload.get('link_id'):
            entity.link_id = str(payload['link_id'])


def linked_entities(sketch) -> list:
    return [
        entity for entity in getattr(sketch, '_entities', ()) or ()
        if getattr(entity, 'link_kind', None)
        and getattr(entity, 'link_source', None)
    ]


def attach_linked_dump(sketch, dumped) -> None:
    """Add ``linked_format`` and per-entity link keys. No-op if none."""
    found = linked_entities(sketch)
    if not found:
        return
    dumped['linked_format'] = SKETCH_LINKED_FORMAT
    by_name = {entity.name: entity for entity in found}
    for rec in dumped.get('entities') or ():
        if not isinstance(rec, dict):
            continue
        entity = by_name.get(rec.get('name'))
        if entity is None:
            continue
        rec.update(link_fields(entity))
        rec['points_si'] = [
            [float(x), float(y)] for x, y in _points_si(entity)
        ]
        rec['closed'] = bool(getattr(entity, 'closed', False))
        _attach_exact_dump(entity, rec)


def require_linked_format(payload) -> int:
    """Return the dump format. Missing is 0 (old files)."""
    if not isinstance(payload, dict):
        return 0
    raw = payload.get('linked_format')
    records = [
        rec for rec in payload.get('entities') or ()
        if isinstance(rec, dict)
    ]
    has_links = any(
        rec.get('link_kind') or rec.get('link_source') for rec in records
    )
    if raw is None:
        if has_links:
            raise LinkedError(FORMAT_LINK_FIELDS, code='linked_format')
        return 0
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise LinkedError(
            FORMAT_NOT_INT.format(raw=raw), code='linked_format')
    if raw <= 0:
        raise LinkedError(
            FORMAT_NON_POSITIVE.format(raw=raw), code='linked_format')
    if raw > SKETCH_LINKED_FORMAT:
        raise LinkedError(
            FORMAT_UNSUPPORTED.format(
                have=SKETCH_LINKED_FORMAT, needed=raw),
            code='linked_format')
    if raw == SKETCH_LINKED_FORMAT and not has_links:
        raise LinkedError(FORMAT_EMPTY, code='linked_format')
    return raw


def owning_part(sketch, part=None):
    """The part a linked curve can resolve against, if any.

    Unwrap a live ``_part`` weakref so ``silhouette`` /
    ``intersection_curve`` / ``face_curves`` resolve during
    ``@part.sketch`` the same way they did when ``_part`` was the
    Part itself. After the wrapper pops ``_part``, fall back to
    ``_part_ref`` for rebuild. Pierce stays on ``_owning_part`` and
    does not use this fallback.
    """
    if part is not None:
        return part
    direct = getattr(sketch, '_part', None)
    if isinstance(direct, weakref.ref):
        direct = direct()
    if direct is not None:
        return direct
    ref = getattr(sketch, '_part_ref', None)
    if isinstance(ref, weakref.ref):
        return ref()
    if callable(ref):
        return ref()
    return None


def source_identifier(source, *, op: str) -> str:
    if isinstance(source, LinkedSource):
        ident = str(source.identifier or '').strip()
    elif isinstance(source, str):
        ident = source.strip()
    else:
        ident = str(
            getattr(source, 'identifier', None)
            or getattr(source, 'name', '')
            or ''
        ).strip()
    if not ident:
        raise LinkedError(
            LINKED_SOURCE_MISSING.format(op=op, ident=''),
            code='missing_source')
    return ident


def require_uv(u, v) -> tuple:
    """Refuse a non-integer or negative isoline count. Sketch is unchanged."""
    for name, value in (('u', u), ('v', v)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise LinkedError(BAD_UV, code='bad_uv')
    return int(u), int(v)


def intersection_curve_into(sketch, face_or_body, *, name=None):
    """Create linked intersection curves on ``sketch``."""
    return _into(
        sketch, INTERSECTION, face_or_body, name=name,
        empty=NO_INTERSECTION,
    )


def silhouette_into(sketch, body, *, name=None):
    """Create linked silhouette curves on ``sketch``."""
    return _into(
        sketch, SILHOUETTE, body, name=name,
        empty=NO_SILHOUETTE,
    )


def face_curves_into(sketch, face, *, u=1, v=1, name=None):
    """Create linked UV isolines on ``sketch``."""
    counts = require_uv(u, v)
    return _into(
        sketch, FACE_CURVES, face, name=name,
        params={'u': counts[0], 'v': counts[1]},
        empty=NO_FACE_CURVES,
    )


def rebuild_linked_curves(sketch, part=None) -> None:
    """Re-derive every linked entity. Missing source refuses."""
    from kenforma.sketch._trim import _restore, _snapshot

    host = owning_part(sketch, part)
    snapshot = _snapshot(sketch)
    try:
        _commit_plan(sketch, _plan_rebuild(sketch, host))
    except Exception:
        _restore(sketch, snapshot)
        raise


def refresh_all_linked_curves(part) -> None:
    """Re-derive every linked sketch on ``part``, or restore all of them."""
    from kenforma.sketch._trim import _restore, _snapshot

    sketches = _linked_sketches(part)
    if not sketches:
        return
    snapshots = [_snapshot(sketch) for sketch in sketches]
    try:
        plans = [
            (sketch, _plan_rebuild(sketch, part)) for sketch in sketches
        ]
        for sketch, plan in plans:
            _commit_plan(sketch, plan)
        return _rerun_downstream(part)
    except Exception:
        for sketch, snapshot in zip(sketches, snapshots):
            _restore(sketch, snapshot)
        raise


def resolve_linked_curves(part, kind: str, ident: str, params, sketch):
    """Re-derive linked curves. Lookup failure is the missing-source refusal."""
    ident = str(ident or '')
    _refuse_cycle_or_order(part, sketch, ident, kind)
    hook = getattr(part, 'resolve_linked_curves', None) if part is not None else None
    if callable(hook):
        found = hook(kind, ident, params)
        if found is None:
            raise LinkedError(
                LINKED_SOURCE_MISSING.format(op=kind, ident=ident),
                code='missing_source')
        return _as_curves(found, kind, ident)
    if part is None:
        raise LinkedError(
            LINKED_SOURCE_MISSING.format(op=kind, ident=ident),
            code='missing_source')
    status = _source_status(part, ident)
    if status == 'missing':
        raise LinkedError(
            LINKED_SOURCE_MISSING.format(op=kind, ident=ident),
            code='missing_source')
    if status == 'suppressed':
        raise LinkedError(
            LINKED_SUPPRESSED.format(op=kind, ident=ident),
            code='suppressed')
    return compute_linked_curves(part, kind, ident, params, sketch)


def compute_linked_curves(part, kind: str, ident: str, params, sketch):
    """Section / silhouette / isolines from a named face or body."""
    if kind == INTERSECTION:
        return _compute_intersection(part, ident, sketch)
    if kind == SILHOUETTE:
        return _compute_silhouette(part, ident, sketch)
    if kind == FACE_CURVES:
        return _compute_face_curves(part, ident, params or {}, sketch)
    raise LinkedError(
        LINKED_SOURCE_MISSING.format(op=kind, ident=ident),
        code='missing_source')


def sketch_from_dict(payload, *, units=None, registry=None, part=None):
    """Rebuild a :class:`Sketch` from :meth:`Sketch.to_dict`.

    A dump without ``linked_format`` is the pre-link form. Every
    entity record is restored; a curve without ``points_si`` keeps
    its name and form.
    """
    from kenforma.color import ColorRegistry
    from kenforma.sketch._base import SketchPlane
    from kenforma.sketch._entities_curve import SketchCurve
    from kenforma.sketch._sketch import Sketch
    from kenforma.units import UnitSystem

    if not isinstance(payload, dict):
        raise LinkedError('sketch dump is not an object.', code='dump')
    require_linked_format(payload)

    plane_value = payload.get('plane', 'XY')
    try:
        plane = SketchPlane(plane_value)
    except (ValueError, KeyError):
        plane = getattr(SketchPlane, str(plane_value), SketchPlane.XY)
    sketch = Sketch(
        plane=plane,
        units=units or UnitSystem(),
        registry=registry or ColorRegistry(),
        name=str(payload.get('name') or 'sketch'),
    )
    if part is not None:
        sketch._part = part

    records = [
        rec for rec in payload.get('entities') or ()
        if isinstance(rec, dict)
    ]
    points = {}
    for rec in records:
        if rec.get('type') != 'point':
            continue
        entity = sketch.point(
            Q_(float(rec.get('x_si', 0.0)), meter),
            Q_(float(rec.get('y_si', 0.0)), meter),
            name=rec.get('name'),
        )
        apply_link_fields(entity, rec)
        points[entity.name] = entity

    for rec in records:
        typ = rec.get('type')
        if typ == 'point':
            continue
        entity = None
        if typ == 'line':
            start = points.get(rec.get('start')) or sketch._points.get(rec.get('start'))
            end = points.get(rec.get('end')) or sketch._points.get(rec.get('end'))
            if start is not None and end is not None:
                entity = sketch.line(start, end, name=rec.get('name'))
        elif typ == 'circle':
            center = points.get(rec.get('center')) or sketch._points.get(rec.get('center'))
            if center is not None:
                entity = sketch.circle(
                    center, Q_(float(rec.get('radius_si', 0.0)), meter),
                    name=rec.get('name'),
                )
        elif typ == 'arc':
            center = points.get(rec.get('center')) or sketch._points.get(rec.get('center'))
            if center is not None:
                entity = sketch.arc(
                    center,
                    Q_(float(rec.get('radius_si', 0.0)), meter),
                    Q_(float(rec.get('start_rad', 0.0)), radian),
                    Q_(float(rec.get('sweep_rad', 0.0)), radian),
                    name=rec.get('name'),
                )
        elif typ == 'curve' or 'points_si' in rec:
            points_si = rec.get('points_si') or ()
            if len(points_si) >= 2:
                qty = [
                    (Q_(float(row[0]), meter), Q_(float(row[1]), meter))
                    for row in points_si
                ]
                entity = sketch.curve_points(
                    qty, closed=bool(rec.get('closed', False)),
                    name=rec.get('name'),
                )
            else:
                name = rec.get('name') or sketch._auto_name('E', sketch._curves)
                entity = SketchCurve(
                    form=str(rec.get('form') or 'points'),
                    name=name,
                    registry=sketch._registry,
                    units=sketch._units,
                    n=int(rec.get('n') or 2),
                    closed=bool(rec.get('closed', False)),
                )
                if rec.get('poles_si'):
                    entity._form = 'bspline'
                    entity._poles_si = tuple(
                        (float(row[0]), float(row[1])) for row in rec['poles_si']
                    )
                    entity._knots = tuple(
                        float(v) for v in rec.get('knots') or ())
                    entity._multiplicities = tuple(
                        int(v) for v in rec.get('multiplicities') or ())
                    entity._degree = int(rec.get('degree') or 1)
                    entity._periodic = bool(rec.get('periodic', False))
                sketch._curves[name] = entity
                sketch._entities.append(entity)
        if entity is not None:
            apply_link_fields(entity, rec)
            _restore_exact(entity, rec)
    return sketch


def apply_polyline(entity, poly: LinkedPolyline) -> None:
    """Move an existing linked curve onto ``poly`` (SI metres)."""
    apply_curve(entity, _polyline_as_curve(poly))


def apply_curve(entity, curve) -> None:
    """Move an existing linked entity onto exact ``curve`` geometry."""
    curve = _as_one_curve(curve)
    if curve.kind == 'line':
        start, end = curve.start, curve.end
        if hasattr(entity, '_start') and hasattr(entity, '_end'):
            _move_point(entity._start, start)
            _move_point(entity._end, end)
            return
        _apply_points_form(entity, (start, end), False)
        return
    if curve.kind == 'circle':
        if hasattr(entity, '_center') and hasattr(entity, '_radius_si'):
            _move_point(entity._center, curve.center)
            entity._radius_si = float(curve.radius)
            return
        _apply_points_form(entity, _circle_samples(curve), True)
        return
    if curve.kind == 'arc':
        if hasattr(entity, '_center') and hasattr(entity, '_radius_si'):
            _move_point(entity._center, curve.center)
            entity._radius_si = float(curve.radius)
            entity._start_rad = float(curve.start_angle)
            entity._sweep_rad = float(curve.sweep)
            derive = getattr(entity, '_derive_end_point', None)
            if callable(derive) and not getattr(entity, '_ends_authored', True):
                entity._start = derive('start', entity._start_rad)
                entity._end = derive(
                    'end', entity._start_rad + entity._sweep_rad)
            return
        _apply_points_form(entity, _arc_samples(curve), False)
        return
    if curve.kind == 'ellipse':
        if hasattr(entity, '_center') and hasattr(entity, '_semi_major'):
            _move_point(entity._center, curve.center)
            entity._semi_major = float(curve.major)
            entity._semi_minor = float(curve.minor)
            entity._angle_rad = float(curve.angle)
            return
        _apply_points_form(entity, _ellipse_samples(curve), True)
        return
    if curve.kind == 'bspline':
        entity._form = 'bspline'
        entity._poles_si = tuple(curve.poles)
        entity._knots = tuple(curve.knots)
        entity._multiplicities = tuple(curve.multiplicities)
        entity._degree = int(curve.degree)
        entity._periodic = bool(curve.periodic)
        entity._closed = bool(curve.periodic or curve.closed)
        if hasattr(entity, 'invalidate_cache'):
            entity.invalidate_cache()
        return
    pts = curve.points_si
    if len(pts) < 2:
        raise LinkedError(
            DEGENERATE.format(op=getattr(entity, 'link_kind', 'curve')),
            code='degenerate')
    _apply_points_form(entity, pts, bool(curve.closed))


def _into(sketch, kind, source, *, name=None, params=None, empty: str):
    from kenforma.sketch._trim import _restore, _snapshot

    snapshot = _snapshot(sketch)
    try:
        if isinstance(source, LinkedSource):
            ident = source_identifier(source, op=kind)
            curves = _as_curves(source, kind, ident)
        else:
            ident = source_identifier(source, op=kind)
            curves = resolve_linked_curves(
                owning_part(sketch), kind, ident, params or {}, sketch,
            )
        if not curves:
            raise LinkedError(empty.format(ident=ident), code='empty')
        _validate_curves(curves, kind)
        entities = []
        count = len(curves)
        for index, curve in enumerate(curves):
            minted = _entity_name(name, index, count)
            entity = _mint(sketch, curve, minted)
            mark_linked(entity, kind, ident, index, params)
            entities.append(entity)
        return tuple(entities)
    except Exception:
        _restore(sketch, snapshot)
        raise


def _plan_rebuild(sketch, part) -> list:
    groups = {}
    for entity in linked_entities(sketch):
        key = (
            str(entity.link_kind),
            str(entity.link_source),
            tuple(sorted((entity.link_params or {}).items())),
        )
        groups.setdefault(key, []).append(entity)
    planned = []
    for (kind, ident, param_items), entities in groups.items():
        params = dict(param_items)
        status = _source_status(part, ident) if part is not None else 'ok'
        if status == 'suppressed':
            continue
        _refuse_cycle_or_order(part, sketch, ident, kind)
        curves = resolve_linked_curves(part, kind, ident, params, sketch)
        if not curves:
            raise LinkedError(_empty_message(kind, ident), code='empty')
        _validate_curves(curves, kind)
        entities.sort(key=lambda item: int(getattr(item, 'link_index', 0) or 0))
        planned.append((entities, curves, kind, ident, params))
    return planned


def _commit_plan(sketch, planned) -> None:
    bindings = [
        _bind_rebuild(sketch, entities, curves, kind, ident)
        for entities, curves, kind, ident, _params in planned
    ]
    for (entities, curves, kind, ident, params), (assignment, drop) in zip(
            planned, bindings):
        used = set()
        for index, curve in enumerate(curves):
            entity = assignment[index]
            if entity is not None and _same_kind(entity, curve):
                apply_curve(entity, curve)
                mark_linked(entity, kind, ident, index, params, keep_id=True)
                used.add(id(entity))
                continue
            if entity is not None and _entity_is_constrained(sketch, entity):
                raise LinkedError(
                    CONSTRAINED_RELINK.format(op=kind, ident=ident),
                    code='constrained_relink')
            keep_name = entity.name if entity is not None else None
            if entity is not None:
                _drop_entity(sketch, entity)
                used.add(id(entity))
            minted = _mint(sketch, curve, keep_name)
            mark_linked(minted, kind, ident, index, params)
        for entity in list(entities) + list(drop):
            if id(entity) not in used:
                if _entity_is_constrained(sketch, entity):
                    raise LinkedError(
                        CONSTRAINED_RELINK.format(op=kind, ident=ident),
                        code='constrained_relink')
                _drop_entity(sketch, entity)


def _bind_rebuild(sketch, entities, curves, kind, ident):
    """Pair existing entities to fresh curves by source identity.

    Constrained entities follow a one-to-one source-edge match that
    moved (a dimension edit), like Convert Entities. Geometry breaks
    ties. A drop, kind change, or ambiguous / retargeted match of a
    constrained entity is refused before any write. Unconstrained
    leftovers may remint in original order.
    """
    curves = [_as_one_curve(curve) for curve in curves]
    taken = set()
    assignment = [None] * len(curves)
    by_key = {}
    for entity in entities:
        by_key.setdefault(_entity_curve_key(entity), []).append(entity)
    for index, curve in enumerate(curves):
        key = _curve_key(curve)
        for entity in by_key.get(key, ()):
            if id(entity) in taken or not _same_kind(entity, curve):
                continue
            assignment[index] = entity
            taken.add(id(entity))
            break
    leftover = [entity for entity in entities if id(entity) not in taken]
    constrained = [
        entity for entity in leftover if _entity_is_constrained(sketch, entity)]
    unconstrained = [
        entity for entity in leftover
        if not _entity_is_constrained(sketch, entity)]
    if constrained:
        _bind_constrained(
            sketch, constrained, curves, assignment, taken, kind, ident,
            one_to_one=len(entities) == len(curves))
    leftover = [
        entity for entity in unconstrained if id(entity) not in taken]
    open_slots = [index for index, item in enumerate(assignment) if item is None]
    drop = []
    for entity, index in zip(leftover, open_slots):
        if _same_kind(entity, curves[index]):
            assignment[index] = entity
            taken.add(id(entity))
        else:
            drop.append(entity)
    drop.extend(entity for entity in leftover if id(entity) not in taken)
    return assignment, drop


def _bind_constrained(sketch, constrained, curves, assignment, taken,
                      kind, ident, *, one_to_one):
    """Match constrained leftovers by unique nearest same-kind source edge.

    ``link_index`` is not identity: an equal-count reorder must not
    retarget a constraint onto a different edge. Geometry breaks ties
    only. A taken, ambiguous, or kind-changing candidate is refused.
    """
    if not one_to_one:
        raise LinkedError(
            CONSTRAINED_RELINK.format(op=kind, ident=ident),
            code='constrained_relink')
    for entity in constrained:
        if id(entity) in taken:
            continue
        candidates = [
            index for index, curve in enumerate(curves)
            if _same_kind(entity, curve)]
        if not candidates:
            raise LinkedError(
                CONSTRAINED_RELINK.format(op=kind, ident=ident),
                code='constrained_relink')
        key = _entity_curve_key(entity)
        ranked = sorted(
            candidates,
            key=lambda index: _curve_distance(key, _curve_key(curves[index])),
        )
        best = ranked[0]
        best_dist = _curve_distance(key, _curve_key(curves[best]))
        if len(ranked) > 1:
            second = _curve_distance(key, _curve_key(curves[ranked[1]]))
            if _is_near_tie(best_dist, second):
                raise LinkedError(
                    CONSTRAINED_RELINK.format(op=kind, ident=ident),
                    code='constrained_relink')
        if assignment[best] is not None or _is_too_far(best_dist):
            raise LinkedError(
                CONSTRAINED_RELINK.format(op=kind, ident=ident),
                code='constrained_relink')
        assignment[best] = entity
        taken.add(id(entity))


def _is_near_tie(best, second) -> bool:
    """True when two candidate distances are within relative tolerance."""
    scale = max(float(best), float(second), _BIND_TIE_ABS)
    return abs(float(second) - float(best)) <= (
        _BIND_TIE_REL * scale + _BIND_TIE_ABS)


def _is_too_far(dist) -> bool:
    cap = _BIND_MAX_DIST
    if cap is None:
        return False
    return float(dist) > float(cap)


def _curve_distance(left, right) -> float:
    """Key distance in m². Angular terms are scaled by radius."""
    if left == right:
        return 0.0
    if not left or not right or left[0] != right[0]:
        return 1.0e9
    kind = left[0]
    if kind == 'line' and len(left) >= 3 and len(right) >= 3:
        return _pt_sq(left[1], right[1]) + _pt_sq(left[2], right[2])
    if kind == 'circle' and len(left) >= 3 and len(right) >= 3:
        return _pt_sq(left[1], right[1]) + _num_sq(left[2], right[2])
    if kind == 'arc' and len(left) >= 5 and len(right) >= 5:
        radius = 0.5 * (float(left[2]) + float(right[2]))
        return (
            _pt_sq(left[1], right[1])
            + _num_sq(left[2], right[2])
            + _ang_sq(radius, left[3], right[3])
            + _ang_sq(radius, left[4], right[4])
        )
    if kind == 'ellipse' and len(left) >= 5 and len(right) >= 5:
        radius = 0.5 * (float(left[2]) + float(right[2]))
        return (
            _pt_sq(left[1], right[1])
            + _num_sq(left[2], right[2])
            + _num_sq(left[3], right[3])
            + _ang_sq(radius, left[4], right[4])
        )
    nums = []
    for a, b in zip(left, right):
        if a == b:
            continue
        if isinstance(a, tuple) and isinstance(b, tuple):
            nums.append(_pt_sq(a, b))
        elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
            nums.append(_num_sq(a, b))
        else:
            return 1.0e9
    if len(left) != len(right):
        return 1.0e9
    return sum(nums) if nums else 1.0e9


def _num_sq(a, b) -> float:
    return (float(a) - float(b)) ** 2


def _pt_sq(left, right) -> float:
    return sum(
        (float(a) - float(b)) ** 2 for a, b in zip(left, right))


def _ang_sq(radius, left, right) -> float:
    return (float(radius) * (float(left) - float(right))) ** 2


def _entity_curve_key(entity):
    return _curve_key(_entity_as_curve(entity))


def _entity_as_curve(entity):
    typ = type(entity).__name__
    if typ == 'SketchLine':
        pts = _points_si(entity)
        if len(pts) >= 2:
            return LinkedCurve(
                kind='line', start=pts[0], end=pts[-1],
                points_si=(pts[0], pts[-1]))
    if typ == 'SketchCircle':
        center = entity.center
        return LinkedCurve(
            kind='circle',
            center=(float(center.x), float(center.y)),
            radius=float(entity.radius), closed=True)
    if typ == 'SketchArc':
        center = entity.center
        return LinkedCurve(
            kind='arc',
            center=(float(center.x), float(center.y)),
            radius=float(entity.radius),
            start_angle=float(entity.start_angle),
            sweep=float(entity.sweep_angle))
    if typ == 'SketchEllipse':
        center = entity.center
        return LinkedCurve(
            kind='ellipse',
            center=(float(center.x), float(center.y)),
            major=float(entity.semi_major),
            minor=float(entity.semi_minor),
            angle=float(entity.angle_rad), closed=True)
    poles = getattr(entity, '_poles_si', None)
    if poles:
        return LinkedCurve(
            kind='bspline', poles=tuple(poles),
            knots=tuple(getattr(entity, '_knots', ()) or ()),
            multiplicities=tuple(getattr(entity, '_multiplicities', ()) or ()),
            degree=int(getattr(entity, '_degree', 1) or 1),
            periodic=bool(getattr(entity, '_periodic', False)),
            closed=bool(getattr(entity, '_periodic', False)),
        )
    pts = _points_si(entity)
    if len(pts) >= 2:
        return LinkedCurve(
            kind='line', start=pts[0], end=pts[-1],
            points_si=(pts[0], pts[-1]))
    return LinkedCurve(kind='line', start=(0.0, 0.0), end=(0.0, 0.0))


def _mint(sketch, curve, name):
    curve = _as_one_curve(curve)
    if curve.kind == 'line':
        start = sketch.point(
            Q_(float(curve.start[0]), meter),
            Q_(float(curve.start[1]), meter),
        )
        end = sketch.point(
            Q_(float(curve.end[0]), meter),
            Q_(float(curve.end[1]), meter),
        )
        return sketch.line(start, end, name=name)
    if curve.kind == 'circle':
        center = sketch.point(
            Q_(float(curve.center[0]), meter),
            Q_(float(curve.center[1]), meter),
        )
        return sketch.circle(
            center, Q_(float(curve.radius), meter), name=name)
    if curve.kind == 'arc':
        center = sketch.point(
            Q_(float(curve.center[0]), meter),
            Q_(float(curve.center[1]), meter),
        )
        return sketch.arc(
            center,
            Q_(float(curve.radius), meter),
            Q_(float(curve.start_angle), radian),
            Q_(float(curve.sweep), radian),
            name=name,
        )
    if curve.kind == 'ellipse':
        center = sketch.point(
            Q_(float(curve.center[0]), meter),
            Q_(float(curve.center[1]), meter),
        )
        return sketch.ellipse(
            center,
            Q_(float(curve.major), meter),
            Q_(float(curve.minor), meter),
            math.degrees(float(curve.angle)),
            name=name,
        )
    if curve.kind == 'bspline':
        return _mint_bspline(sketch, curve, name)
    pts = [
        (Q_(float(x), meter), Q_(float(y), meter))
        for x, y in curve.points_si
    ]
    return sketch.curve_points(pts, closed=bool(curve.closed), name=name)


def _mint_bspline(sketch, curve, name):
    from kenforma.sketch._entities_curve import SketchCurve

    name = name or sketch._auto_name('E', sketch._curves)
    if name in sketch._curves:
        raise ValueError(f"Curve '{name}' already exists in sketch")
    entity = SketchCurve(
        form='bspline',
        name=name,
        registry=sketch._registry,
        units=sketch._units,
        n=max(32, len(curve.poles)),
        closed=bool(curve.periodic or curve.closed),
    )
    entity._poles_si = tuple(curve.poles)
    entity._knots = tuple(curve.knots)
    entity._multiplicities = tuple(curve.multiplicities)
    entity._degree = int(curve.degree)
    entity._periodic = bool(curve.periodic)
    sketch._curves[name] = entity
    sketch._entities.append(entity)
    return entity


def _as_curves(found, kind, ident) -> tuple:
    if isinstance(found, LinkedSource):
        return tuple(_as_one_curve(item) for item in found.curves)
    if isinstance(found, (LinkedCurve, LinkedPolyline)):
        return (_as_one_curve(found),)
    if isinstance(found, (list, tuple)):
        out = []
        for item in found:
            if isinstance(item, (LinkedCurve, LinkedPolyline)):
                out.append(_as_one_curve(item))
            elif isinstance(item, (list, tuple)) and item:
                out.append(_as_one_curve(LinkedPolyline(
                    points_si=_pairs(item), closed=False,
                )))
        return tuple(out)
    raise LinkedError(
        LINKED_SOURCE_MISSING.format(op=kind, ident=ident),
        code='missing_source')


def _as_one_curve(item):
    if isinstance(item, LinkedCurve):
        return item
    if isinstance(item, LinkedPolyline):
        return _polyline_as_curve(item)
    raise LinkedError(DEGENERATE.format(op='curve'), code='degenerate')


def _polyline_as_curve(poly: LinkedPolyline) -> LinkedCurve:
    pts = _pairs(poly.points_si)
    if len(pts) == 2 and not poly.closed:
        return LinkedCurve(kind='line', start=pts[0], end=pts[1],
                           points_si=pts)
    return LinkedCurve(kind='polyline', points_si=pts, closed=bool(poly.closed))


def _pairs(points) -> tuple:
    out = []
    for row in points:
        out.append((float(row[0]), float(row[1])))
    return tuple(out)


def _points_si(entity):
    if hasattr(entity, '_start') and hasattr(entity, '_end'):
        start, end = entity._start, entity._end
        return (
            (float(start.x), float(start.y)),
            (float(end.x), float(end.y)),
        )
    if getattr(entity, 'entity_type', None) is not None:
        name = getattr(entity.entity_type, 'name', '')
        if name == 'CIRCLE' and hasattr(entity, '_semi_major'):
            return _ellipse_samples(LinkedCurve(
                kind='ellipse',
                center=(float(entity.center.x), float(entity.center.y)),
                major=float(entity.semi_major),
                minor=float(entity.semi_minor),
                angle=float(entity.angle_rad),
            ))
        if name == 'CIRCLE':
            return _circle_samples(LinkedCurve(
                kind='circle',
                center=(float(entity.center.x), float(entity.center.y)),
                radius=float(entity.radius),
            ))
        if name == 'ARC':
            return _arc_samples(LinkedCurve(
                kind='arc',
                center=(float(entity.center.x), float(entity.center.y)),
                radius=float(entity.radius),
                start_angle=float(entity.start_angle),
                sweep=float(entity.sweep_angle),
            ))
    poles = getattr(entity, '_poles_si', None)
    if poles:
        return tuple((float(x), float(y)) for x, y in poles)
    pts = getattr(entity, '_points', None)
    if pts is None:
        return ()
    scale = float(entity._length_to_si(1.0))
    return tuple(
        (float(x) * scale, float(y) * scale) for x, y in np.asarray(pts)
    )


def _empty_message(kind, ident) -> str:
    if kind == INTERSECTION:
        return NO_INTERSECTION.format(ident=ident)
    if kind == SILHOUETTE:
        return NO_SILHOUETTE.format(ident=ident)
    return NO_FACE_CURVES.format(ident=ident)


def _compute_intersection(part, ident, sketch):
    shape = _occ_target(part, ident, INTERSECTION, sketch)
    frame = _sketch_frame(sketch)
    edges = _section_edges(shape, frame, ident)
    curves, failed = _edges_to_curves(
        ((edge, False) for edge in edges), frame, required=True)
    if failed:
        raise LinkedError(SECTION_FAILED.format(ident=ident),
                          code='section_failed')
    if not curves:
        raise LinkedError(NO_INTERSECTION.format(ident=ident), code='empty')
    return curves


def _compute_silhouette(part, ident, sketch):
    shape = _occ_target(part, ident, SILHOUETTE, sketch)
    frame = _sketch_frame(sketch)
    curves = _dedup_curves(
        _merge_collinear_curves(
            _edges_to_curves(_silhouette_edges(shape, frame, ident), frame)[0]
        )
    )
    if not curves:
        raise LinkedError(NO_SILHOUETTE.format(ident=ident), code='empty')
    return curves


def _compute_face_curves(part, ident, params, sketch):
    u = int(params.get('u', 1) or 0)
    v = int(params.get('v', 1) or 0)
    if u == 0 and v == 0:
        raise LinkedError(NO_FACE_CURVES.format(ident=ident), code='empty')
    faces = _occ_faces(part, ident, FACE_CURVES, sketch=sketch)
    frame = _sketch_frame(sketch)
    curves = []
    for face in faces:
        curves.extend(_edges_to_curves(
            ((edge, False) for edge in _iso_edges(face, u, v, ident)),
            frame)[0])
    out = _dedup_curves(tuple(c for c in curves if c is not None))
    if not out:
        raise LinkedError(NO_FACE_CURVES.format(ident=ident), code='empty')
    return out


def _occ_target(part, ident, op, sketch=None):
    if not _occ_available():
        raise LinkedError(OCC_REQUIRED, code='occ_required')
    faces = _try_occ_faces(part, ident, sketch=sketch)
    if faces:
        return _as_compound(faces) if len(faces) > 1 else faces[0]
    node = _source_node(part, ident)
    if node is None:
        raise LinkedError(
            LINKED_SOURCE_MISSING.format(op=op, ident=ident),
            code='missing_source')
    if getattr(node, 'suppressed', False):
        raise LinkedError(
            LINKED_SUPPRESSED.format(op=op, ident=ident),
            code='suppressed')
    return _evaluate_named_body(part, node, sketch)


def _occ_faces(part, ident, op, *, sketch=None):
    if not _occ_available():
        raise LinkedError(OCC_REQUIRED, code='occ_required')
    faces = _try_occ_faces(part, ident, sketch=sketch)
    if faces:
        return faces
    raise LinkedError(
        LINKED_SOURCE_MISSING.format(op=op, ident=ident),
        code='missing_source')


def _try_occ_faces(part, ident, *, sketch=None):
    face = _try_named_face(part, ident)
    if face is None:
        return ()
    getter = getattr(face, 'occ_faces', None)
    if not callable(getter):
        return ()
    try:
        compound = _pre_sketch_compound(part, sketch)
        if compound is None:
            return tuple(getter() or ())
        return tuple(getter(compound=compound) or ())
    except LinkedError:
        raise
    except Exception:
        return ()


def _pre_sketch_compound(part, sketch):
    """The model as it stood before ``sketch``, or None for the whole.

    A cut or extrude of this sketch comes after it, so the whole model
    has already lost (or merged) the face the linked curve reads. None
    when the sketch is not registered yet: nothing consumes it.
    """
    if sketch is None:
        return None
    sk_index, _node = _sketch_feature(part, sketch)
    if sk_index is None:
        return None
    if not any(getattr(n, 'kind', None) not in ('sketch',)
               for n in list(getattr(part, '_features', ()) or ())[sk_index + 1:]):
        return None
    stop = _stop_before_sketch(part, sketch)
    if stop is None:
        return None
    _ev, compound, _solids = _evaluate_model(part, stop_after=stop)
    return compound


def _evaluate_shape(part, stop_after=None):
    evaluator, compound, solids = _evaluate_model(part, stop_after=stop_after)
    if solids:
        return solids[0]
    return compound


def _evaluate_model(part, stop_after=None):
    from kenforma.export._step.errors import ExportUnavailableError
    from kenforma.export.step import FeatureEvaluator

    _flush_model_checkpoints()
    try:
        evaluator = FeatureEvaluator(part, posed=False)
        compound, solids = evaluator.evaluate(
            stop_after=stop_after, use_cache=False)
    except ExportUnavailableError as exc:
        raise LinkedError(OCC_REQUIRED, code='occ_required') from exc
    return evaluator, compound, solids


def _flush_model_checkpoints() -> None:
    """Write the model run's queued prefix checkpoints first.

    A cold evaluate clears the process-wide checkpoint queue without
    writing it (the ``use_cache=False`` arm of
    ``FeatureEvaluator.evaluate`` calls ``drop_pending_checkpoints``).
    A linked walk straight after a model run would otherwise throw
    that run's prefixes away (Kernel K1 / KR-B N1 on #4330).
    """
    from kenforma.geometry import disk_cache

    if disk_cache.checkpoints_enabled():
        disk_cache.flush_pending_checkpoints()


def _evaluate_named_body(part, node, sketch):
    stop = _stop_before_sketch(part, sketch)
    if stop is None:
        stop = getattr(node, 'name', None)
    evaluator, compound, solids = _evaluate_model(part, stop_after=stop)
    exploded = list(_iter_solids(compound))
    if not exploded:
        for shape in solids or ():
            exploded.extend(_iter_solids(shape))
    seed = None
    lookup = getattr(evaluator, '_lookup_seed', None)
    if callable(lookup):
        found = lookup(getattr(node, 'name', ''), node)
        if found:
            seed = found[0]
    if seed is not None:
        matched = _match_solid(exploded, seed)
        if matched is not None:
            return matched
        lineage = _lineage_solid(exploded, seed)
        if (lineage is not None
                and not _seed_is_other_body(seed, lineage, exploded)):
            return lineage
        # Fuse remints TShapes. Only a union operand, or the base of
        # a difference, may follow to the boolean result.
        consumer = _consumed_result_node(part, node)
        if consumer is not None and callable(lookup):
            found = lookup(getattr(consumer, 'name', ''), consumer)
            if found:
                result = found[0]
                matched = _match_solid(exploded, result)
                if matched is not None:
                    return matched
                lineage = _lineage_solid(exploded, result)
                if lineage is not None:
                    return lineage
        # A later cut remints every face of a joined body (#4319 K4),
        # so no lineage survives, but its material does. Take the one
        # solid that still holds most of it. A cut-away body holds
        # none and a merge=False overlap holds it twice: both refuse.
        holder = _majority_holder(exploded, seed)
        if holder is not None:
            return holder
        raise LinkedError(
            LINKED_SOURCE_MISSING.format(
                op='linked_curve', ident=getattr(node, 'name', '')),
            code='missing_source')
    raise LinkedError(
        LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident=getattr(node, 'name', '')),
        code='missing_source')


def _stop_before_sketch(part, sketch):
    sk_index, _sk_node = _sketch_feature(part, sketch)
    if sk_index is None:
        return None
    last = None
    # Must match FeatureEvaluator.evaluate's non-body continue set.
    # A skipped kind as stop_after never hits the break and later
    # solids would then mutate the linked source.
    skip = {
        'sketch', 'wrapped_section', 'helix', 'polyline_path',
        'sketch_3d',
        'reference_axis', 'reference_point', 'coordinate_system',
        'derived_sketch',
    }
    # Must also match its node filter (#3738). evaluate walks
    # active_feature_nodes, so a suppressed, past-the-bar, skipped or
    # boolean-consumed node as stop_after never hits the break and
    # later features (a Pocket after the sketch) leak into the
    # linked source. Match by identity: raw indices keep the slots
    # of dropped nodes.
    from kenforma.part.active import active_feature_nodes

    active = {id(node) for node in active_feature_nodes(part)}
    for index, node in enumerate(getattr(part, '_features', ()) or ()):
        if index >= sk_index:
            break
        if getattr(node, 'kind', None) in skip:
            continue
        if id(node) not in active:
            continue
        last = getattr(node, 'name', None)
    return last


def _iter_solids(shape):
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    if shape is None:
        return ()
    try:
        if shape.IsNull():
            return ()
    except Exception:
        pass
    found = []
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        found.append(topods.Solid(walk.Current()))
        walk.Next()
    if found:
        return tuple(found)
    return (shape,)


def _shape_bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    if box.IsVoid():
        return None
    return box.Get()


def _bbox_span(bbox):
    if bbox is None:
        return 0.0
    return max(bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2], 0.0)


def _match_solid(solids, seed):
    seed_box = _shape_bbox(seed)
    if seed_box is None:
        return None
    for solid in solids:
        other = _shape_bbox(solid)
        if other is None:
            continue
        if all(abs(a - b) <= _SEED_MATCH_MM for a, b in zip(seed_box, other)):
            return solid
    return None


def _same_tshape(a, b) -> bool:
    try:
        return bool(a.IsSame(b) or a.IsPartner(b))
    except Exception:
        return False


def _iter_faces(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    if shape is None:
        return ()
    try:
        if shape.IsNull():
            return ()
    except Exception:
        return ()
    found = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        found.append(topods.Face(walk.Current()))
        walk.Next()
    return tuple(found)


def _shares_lineage_face(seed, solid) -> bool:
    seed_faces = _iter_faces(seed)
    if not seed_faces:
        return False
    live_faces = _iter_faces(solid)
    for source in seed_faces:
        for live in live_faces:
            if _same_tshape(source, live):
                return True
    return False


def _consumed_result_node(part, node):
    """Later union, or difference-base, that ate this body, or None.

    A difference tool or any intersection operand must not follow
    (``missing_source``). A cut_extrude does not name its base.
    """
    current = getattr(node, 'name', None)
    result = None
    if not current:
        return None
    for feat in getattr(part, '_features', ()) or ():
        if not _may_follow_boolean(feat, current):
            continue
        result = feat
        current = getattr(feat, 'name', current)
    return result


def _may_follow_boolean(feat, current) -> bool:
    kind = getattr(feat, 'kind', None)
    params = getattr(feat, 'params', None) or {}
    if kind == 'union':
        names = set()
        for raw in params.get('bodies') or ():
            names.add(raw if isinstance(raw, str) else getattr(raw, 'name', None))
        for child in getattr(feat, 'children', None) or ():
            names.add(getattr(child, 'name', None))
        return current in names
    if kind == 'difference':
        base = params.get('base')
        if base is None:
            children = getattr(feat, 'children', None) or ()
            base = getattr(children[0], 'name', None) if children else None
        return current == base
    return False


def _lineage_solid(solids, seed):
    """The unique live solid that shares this body's TShape lineage."""
    if seed is None:
        return None
    hits = []
    for solid in solids:
        if _same_tshape(seed, solid) or _shares_lineage_face(seed, solid):
            hits.append(solid)
    if len(hits) == 1:
        return hits[0]
    return None


def _seed_is_other_body(seed, solid, solids=()) -> bool:
    seed_box = _shape_bbox(seed)
    solid_box = _shape_bbox(solid)
    if seed_box is None or solid_box is None:
        return False
    if all(abs(a - b) <= _SEED_CONTAIN_MM for a, b in zip(seed_box, solid_box)):
        return False
    seed_span = _bbox_span(seed_box)
    solid_span = _bbox_span(solid_box)
    if solid_span <= seed_span * _SEED_SPAN_RATIO:
        return False
    pad = _SEED_CONTAIN_MM
    inside_box = (
        seed_box[0] >= solid_box[0] - pad
        and seed_box[1] >= solid_box[1] - pad
        and seed_box[2] >= solid_box[2] - pad
        and seed_box[3] <= solid_box[3] + pad
        and seed_box[4] <= solid_box[4] + pad
        and seed_box[5] <= solid_box[5] + pad
    )
    if not inside_box:
        return False
    # A join extrude fuses into its neighbour and keeps all of its
    # material there: that solid is its body. Only when exactly one
    # solid holds the material (merge=False overlap holds it twice).
    if not _seed_material_inside(seed, solid):
        return True
    holders = [
        other for other in solids
        if other is not solid and _seed_material_inside(seed, other)]
    return bool(holders)


def _seed_material_inside(seed, solid) -> bool:
    """True when all of the seed's volume is still inside ``solid``.

    A join (boss) extrude fused into its neighbour keeps every bit of
    its material; a body that was cut away keeps none, even when its
    lineage face survives on an abutting neighbour.
    """
    share = _seed_volume_share(seed, solid)
    return share is not None and share >= 1.0 - _SEED_INSIDE_REL


def _majority_holder(solids, seed):
    """The one solid holding more than half of the seed's volume.

    "More than half" means a share above _SEED_MAJORITY +
    _SEED_INSIDE_REL: an exact half that comes back a hair over 0.5
    is not a majority (#4339; Kernel r765_ NIT-1).
    """
    holders = []
    for solid in solids:
        share = _seed_volume_share(seed, solid)
        if share is not None and share > _SEED_MAJORITY + _SEED_INSIDE_REL:
            holders.append(solid)
    if len(holders) == 1:
        return holders[0]
    return None


def _seed_volume_share(seed, solid):
    """Fraction of the seed's volume inside ``solid``, or None.

    None (fail-closed: not inside) when the seed has no volume or the
    Common fails, reports errors, or is not done (KR-B N3 on #4319).
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    try:
        whole = GProp_GProps()
        brepgprop.VolumeProperties(seed, whole)
        seed_vol = abs(whole.Mass())
        if seed_vol <= 0.0:
            return None
        common = BRepAlgoAPI_Common(seed, solid)
        has_errors = getattr(common, 'HasErrors', None)
        if callable(has_errors) and has_errors():
            return None
        if not common.IsDone():
            return None
        shared = GProp_GProps()
        brepgprop.VolumeProperties(common.Shape(), shared)
        return abs(shared.Mass()) / seed_vol
    except (RuntimeError, TypeError, ValueError):
        return None


def _section_edges(shape, frame, ident):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    origin = _to_mm(frame.origin)
    plane = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(*origin), gp_Dir(*frame.normal)),
        -1.0e6, 1.0e6, -1.0e6, 1.0e6,
    ).Face()
    section = BRepAlgoAPI_Section(shape, plane)
    for method in ('ComputePCurveOn1', 'Approximation'):
        setter = getattr(section, method, None)
        if callable(setter):
            try:
                setter(True)
            except Exception:
                pass
    try:
        section.Build()
    except Exception as exc:
        raise LinkedError(
            SECTION_FAILED.format(ident=ident), code='section_failed') from exc
    if not section.IsDone():
        raise LinkedError(
            SECTION_FAILED.format(ident=ident), code='section_failed')
    return _iter_edges(section.Shape())


def _silhouette_edges(shape, frame, ident):
    edges = list(_hlr_outline_edges(shape, frame, ident))
    if not edges:
        raise LinkedError(HLR_EMPTY.format(ident=ident), code='hlr_empty')
    return tuple(edges)


def _hlr_outline_edges(shape, frame, ident):
    # HLR is aimed along ax_x × ax_y. XZ is deliberately left-handed
    # (normal is +Y, the cross is −Y); see kenforma.geometry.sketch_frame.
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.HLRAlgo import HLRAlgo_Projector
    from OCC.Core.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

    main = _cross(frame.ax_x, frame.ax_y)
    if _norm(main) < POINT_MATCH_M:
        main = frame.normal
    projector = HLRAlgo_Projector(
        gp_Ax2(gp_Pnt(*_to_mm(frame.origin)),
               gp_Dir(*main), gp_Dir(*frame.ax_x)))
    algo = HLRBRep_Algo()
    algo.Add(shape)
    algo.Projector(projector)
    algo.Update()
    algo.Hide()
    hlr = HLRBRep_HLRToShape(algo)
    outline = list(_hlr_compound_edges(hlr, 'OutLineVCompound'))
    visible = list(_hlr_compound_edges(hlr, 'VCompound'))
    if not outline and not visible:
        raise LinkedError(HLR_EMPTY.format(ident=ident), code='hlr_empty')
    outer = _projected_outer_edges(outline, visible, ident=ident)
    if not outer:
        raise LinkedError(WALK_FAILED.format(ident=ident), code='walk_failed')
    return tuple((edge, True) for edge in outer)


def _hlr_compound_edges(hlr, name):
    getter = getattr(hlr, name, None)
    if not callable(getter):
        return ()
    try:
        compound = getter()
    except Exception:
        return ()
    if compound is None:
        return ()
    try:
        if compound.IsNull():
            return ()
    except Exception:
        return ()
    return _iter_edges(compound)


def _projected_outer_edges(outline, visible, ident='body'):
    """True outline: HLR OutLineV plus sharp edges on the outer wire."""
    # Walk original HLR edges first so circle/line types survive.
    # ConnectEdgesToWires is the fallback when the 2D walk cannot
    # close; it may rebuild edges. A walk or join that cannot close
    # is walk_failed, not empty — the body still has an outline.
    candidates = _dedup_projected_edges(
        _split_at_t_junctions(
            _dedup_projected_edges(list(outline) + list(visible))))
    walked = _outer_walk(candidates)
    if walked:
        return walked
    try:
        wires = _connect_edges_to_wires(candidates)
    except Exception as exc:
        raise LinkedError(WALK_FAILED.format(ident=ident),
                          code='walk_failed') from exc
    closed = [wire for wire in wires if _wire_is_closed(wire)]
    if closed:
        best = max(closed, key=_wire_area)
        return _iter_edges(best)
    raise LinkedError(WALK_FAILED.format(ident=ident), code='walk_failed')


def _split_at_t_junctions(edges):
    """Split each straight edge where another edge ends on its interior.

    HLR hands back one visible edge for a whole step line (a stepped
    body seen side-on: the lower block's top edge runs under the end
    of the upper block's wall). The 2D walk only turns at shared
    endpoints, so it could not close that outline (walk_failed).
    HLR edges carry only a curve on the projection plane, so this
    reads them through BRepAdaptor_Curve and rebuilds line pieces.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.GeomAbs import GeomAbs_Line

    ends = []
    for edge in edges:
        try:
            adapt = BRepAdaptor_Curve(edge)
            ends.append(adapt.Value(adapt.FirstParameter()))
            ends.append(adapt.Value(adapt.LastParameter()))
        except Exception:
            continue
    out = []
    for edge in edges:
        try:
            adapt = BRepAdaptor_Curve(edge)
            is_line = adapt.GetType() == GeomAbs_Line
            first, last = adapt.FirstParameter(), adapt.LastParameter()
        except Exception:
            is_line = False
        if not is_line or last <= first:
            out.append(edge)
            continue
        line = adapt.Line()
        span = last - first
        cuts = set()
        for point in ends:
            param = _line_param(line, point)
            if not first + 1.0e-6 * span < param < last - 1.0e-6 * span:
                continue
            if line.Distance(point) <= _WIRE_TOL_MM:
                cuts.add(param)
        if not cuts:
            out.append(edge)
            continue
        bounds = [first] + sorted(cuts) + [last]
        pieces = []
        for lo, hi in zip(bounds, bounds[1:]):
            built = BRepBuilderAPI_MakeEdge(adapt.Value(lo), adapt.Value(hi))
            if not built.IsDone():
                pieces = None
                break
            pieces.append(built.Edge())
        out.extend(pieces if pieces else [edge])
    return out


def _line_param(line, point):
    loc = line.Location()
    direction = line.Direction()
    return ((point.X() - loc.X()) * direction.X()
            + (point.Y() - loc.Y()) * direction.Y()
            + (point.Z() - loc.Z()) * direction.Z())


def _connect_edges_to_wires(edges):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_WIRE
    from OCC.Core.TopTools import TopTools_HSequenceOfShape
    from OCC.Core.TopoDS import topods

    if not edges:
        return ()
    seq = TopTools_HSequenceOfShape()
    for edge in edges:
        seq.Append(edge)
    wires = TopTools_HSequenceOfShape()
    try:
        ShapeAnalysis_FreeBounds.ConnectEdgesToWires(
            seq, _WIRE_TOL_MM, False, wires)
    except TypeError:
        try:
            wires = ShapeAnalysis_FreeBounds.ConnectEdgesToWires(
                seq, _WIRE_TOL_MM, False)
        except Exception:
            return ()
    except Exception:
        return ()
    if wires is None:
        return ()
    found = []
    try:
        length = int(wires.Length())
    except Exception:
        return ()
    for index in range(1, length + 1):
        try:
            item = wires.Value(index)
            kind = item.ShapeType()
        except Exception:
            continue
        if kind == TopAbs_WIRE:
            found.append(topods.Wire(item))
            continue
        if kind == TopAbs_EDGE:
            try:
                built = BRepBuilderAPI_MakeWire(topods.Edge(item))
                if built.IsDone():
                    found.append(built.Wire())
            except Exception:
                continue
            continue
        for edge in _iter_edges(item):
            try:
                built = BRepBuilderAPI_MakeWire(edge)
                if built.IsDone():
                    found.append(built.Wire())
            except Exception:
                continue
    return tuple(found)


def _wire_is_closed(wire) -> bool:
    try:
        return bool(wire.Closed())
    except Exception:
        return False


def _wire_area(wire):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    try:
        built = BRepBuilderAPI_MakeFace(wire, True)
        if built.IsDone():
            props = GProp_GProps()
            brepgprop.SurfaceProperties(built.Face(), props)
            return abs(float(props.Mass()))
    except Exception:
        pass
    return _wire_shoelace(wire)


def _wire_shoelace(wire):
    pts = []
    for edge in _iter_edges(wire):
        ends = _projected_ends(edge)
        if ends is None:
            continue
        if not pts:
            pts.append(ends[0])
        pts.append(ends[1])
    if len(pts) < 3:
        return 0.0
    area = 0.0
    for index, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(index + 1) % len(pts)]
        area += x0 * y1 - x1 * y0
    return abs(area) * 0.5


def _projected_ends(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.TopAbs import TopAbs_REVERSED

    try:
        adapt = BRepAdaptor_Curve(edge)
        first, last = adapt.FirstParameter(), adapt.LastParameter()
        p0, p1 = adapt.Value(first), adapt.Value(last)
        if edge.Orientation() == TopAbs_REVERSED:
            p0, p1 = p1, p0
    except Exception:
        return None
    return ((p0.X(), p0.Y()), (p1.X(), p1.Y()))


def _snap_key(point, tol=_WIRE_TOL_MM):
    return (round(point[0] / tol), round(point[1] / tol))


def _dedup_projected_edges(edges):
    """Drop coincident HLR copies (front and back of the same outline)."""
    seen = set()
    out = []
    leftovers = []
    for edge in edges:
        info = _edge_walk_info(edge)
        if info is None:
            leftovers.append(edge)
            continue
        a, b = info[0], info[1]
        mid = _projected_midpoint(edge)
        ends = tuple(sorted((_snap_key(a), _snap_key(b))))
        key = (
            _projected_curve_type(edge),
            ends,
            _snap_key(mid) if mid is not None else None,
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(edge)
    out.extend(leftovers)
    return out


def _projected_curve_type(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    try:
        return int(BRepAdaptor_Curve(edge).GetType())
    except Exception:
        return -1


def _projected_midpoint(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    try:
        adapt = BRepAdaptor_Curve(edge)
        first, last = adapt.FirstParameter(), adapt.LastParameter()
        mid = adapt.Value(0.5 * (first + last))
    except Exception:
        return None
    return (mid.X(), mid.Y())


def _outer_walk(edges):
    """Walk the outer 2D cycle, including concave outline edges."""
    owned = []
    closed_edges = []
    for edge in edges:
        info = _edge_walk_info(edge)
        if info is None:
            continue
        a, b, tan_a, tan_b = info
        ka, kb = _snap_key(a), _snap_key(b)
        if ka == kb:
            closed_edges.append(edge)
            continue
        owned.append((edge, a, b, tan_a, tan_b))
    if not owned:
        return tuple(closed_edges)
    clusters = {}
    tans = {}
    adj = {}
    for edge, a, b, tan_a, tan_b in owned:
        ka, kb = _snap_key(a), _snap_key(b)
        clusters.setdefault(ka, a)
        clusters.setdefault(kb, b)
        tans[(id(edge), ka)] = tan_a
        tans[(id(edge), kb)] = tan_b
        adj.setdefault(ka, []).append((kb, edge))
        adj.setdefault(kb, []).append((ka, edge))
    if not adj:
        return tuple(closed_edges)
    start = min(adj, key=lambda key: (clusters[key][0], clusters[key][1]))
    # First heading is +X in millimetres, not snap-key units. That
    # assumption holds only because `start` is the min-x, then min-y
    # node: the outer cycle leaves that corner into +X (or a first
    # left turn from +X). A different start would need a different
    # seed heading.
    incoming = (1.0, 0.0)
    used = set()
    path = []
    here = start
    for _ in range(len(owned) + 2):
        options = [
            (dest, edge) for dest, edge in adj.get(here, ())
            if id(edge) not in used
        ]
        if not options:
            break

        def turn_key(item):
            dest, edge = item
            out = tans.get((id(edge), here))
            if out is None:
                nxt = clusters[dest]
                cur = clusters[here]
                out = (nxt[0] - cur[0], nxt[1] - cur[1])
            turn = _heading_turn(incoming, out)
            # Never take an exact reversal while another option exists.
            uturn = 1 if abs(abs(turn) - math.pi) <= _UTURN_RAD else 0
            return (uturn, -turn)

        dest, edge = min(options, key=turn_key)
        used.add(id(edge))
        path.append(edge)
        leave = tans.get((id(edge), dest))
        if leave is None:
            cur = clusters[here]
            nxt = clusters[dest]
            incoming = (nxt[0] - cur[0], nxt[1] - cur[1])
        else:
            incoming = (-leave[0], -leave[1])
        here = dest
        if here == start and path:
            break
    if here != start or len(path) < 3:
        return tuple(closed_edges) if closed_edges and not path else ()
    return tuple(path)


def _turn_angle(prev, cur, nxt):
    ax, ay = cur[0] - prev[0], cur[1] - prev[1]
    bx, by = nxt[0] - cur[0], nxt[1] - cur[1]
    return math.atan2(ax * by - ay * bx, ax * bx + ay * by)


def _heading_turn(incoming, outgoing):
    ax, ay = incoming
    bx, by = outgoing
    return math.atan2(ax * by - ay * bx, ax * bx + ay * by)


def _edge_walk_info(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.gp import gp_Pnt, gp_Vec

    try:
        adapt = BRepAdaptor_Curve(edge)
        first, last = adapt.FirstParameter(), adapt.LastParameter()
        p0, p1 = adapt.Value(first), adapt.Value(last)
        v0, v1 = gp_Vec(), gp_Vec()
        a0, a1 = gp_Pnt(), gp_Pnt()
        try:
            adapt.D1(first, a0, v0)
            adapt.D1(last, a1, v1)
            tan0 = (v0.X(), v0.Y())
            tan1 = (-v1.X(), -v1.Y())
        except Exception:
            tan0 = (p1.X() - p0.X(), p1.Y() - p0.Y())
            tan1 = (p0.X() - p1.X(), p0.Y() - p1.Y())
        if edge.Orientation() == TopAbs_REVERSED:
            p0, p1 = p1, p0
            tan0, tan1 = tan1, tan0
    except Exception:
        return None
    return (
        (p0.X(), p0.Y()),
        (p1.X(), p1.Y()),
        tan0,
        tan1,
    )


def _iso_edges(occ_face, u_count, v_count, ident=''):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface

    bounds = BRepAdaptor_Surface(occ_face, True)
    u0, u1 = bounds.FirstUParameter(), bounds.LastUParameter()
    v0, v1 = bounds.FirstVParameter(), bounds.LastVParameter()
    surf = BRep_Tool.Surface(occ_face)
    edges = []
    for index in range(v_count):
        t = (index + 1) / (v_count + 1)
        edges.append(_iso_to_edge(surf.UIso(u0 + t * (u1 - u0)), v0, v1))
    for index in range(u_count):
        t = (index + 1) / (u_count + 1)
        edges.append(_iso_to_edge(surf.VIso(v0 + t * (v1 - v0)), u0, u1))
    return tuple(
        piece
        for edge in edges if edge is not None
        for piece in _trim_to_face(edge, occ_face, ident))


def _trim_to_face(edge, occ_face, ident=''):
    """Keep only the parts of an isoline edge that lie on the face.

    The UV bounds are the face's untrimmed box, so an isoline can run
    past a non-rectangular boundary or across a hole. Common with the
    face clips it to the face's outer wire and its holes. Pieces of one
    isoline are sorted by parameter along the untrimmed curve, touching
    fragments are merged, and zero-length or on-boundary pieces drop.
    A failed Common raises :class:`LinkedError` with
    :data:`NO_FACE_CURVES` rather than dropping the isoline silently.
    """
    pieces = []
    for piece in _common_edge_pieces(edge, occ_face, ident):
        if _edge_length_m(piece) <= POINT_MATCH_M:
            continue
        if _piece_midpoint_on_boundary(piece, occ_face):
            continue
        t0, t1 = _piece_params_on_carrier(piece, edge)
        pieces.append((t0, t1, piece))
    pieces.sort(key=lambda item: (item[0], item[1]))
    merged = []
    for t0, t1, piece in pieces:
        if merged and _carrier_points_touch(edge, merged[-1][1], t0):
            prev_t0, prev_t1, prev_piece = merged[-1]
            merged[-1] = (prev_t0, max(prev_t1, t1), prev_piece)
        else:
            merged.append((t0, t1, piece))
    out = []
    geom = _geom_of_edge(edge)
    for t0, t1, piece in merged:
        rebuilt = _iso_to_edge(geom, t0, t1) if geom is not None else None
        out.append(rebuilt if rebuilt is not None else piece)
    return tuple(out)


def _common_edge_pieces(edge, occ_face, ident):
    """EDGE result of Common, or :class:`LinkedError` if Common failed."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common

    try:
        common = BRepAlgoAPI_Common(edge, occ_face)
    except RuntimeError as exc:
        raise LinkedError(
            NO_FACE_CURVES.format(ident=ident), code='empty') from exc
    has_errors = getattr(common, 'HasErrors', None)
    if callable(has_errors):
        try:
            erred = bool(has_errors())
        except RuntimeError as exc:
            raise LinkedError(
                NO_FACE_CURVES.format(ident=ident), code='empty') from exc
        if erred:
            raise LinkedError(
                NO_FACE_CURVES.format(ident=ident), code='empty')
    try:
        done = bool(common.IsDone())
    except RuntimeError as exc:
        raise LinkedError(
            NO_FACE_CURVES.format(ident=ident), code='empty') from exc
    if not done:
        raise LinkedError(NO_FACE_CURVES.format(ident=ident), code='empty')
    return _iter_edges(common.Shape())


def _edge_length_m(edge) -> float:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint

    try:
        return float(GCPnts_AbscissaPoint.Length(BRepAdaptor_Curve(edge))) / _MM
    except RuntimeError:
        return 0.0


def _piece_midpoint_on_boundary(edge, occ_face) -> bool:
    """True when the piece lies on the face boundary, not across it.

    One midpoint is not enough: at a notch step equal to the tolerance
    Common hands back the unsplit isoline and its midpoint can sit ON
    the step, which dropped a whole interior line (#4315 K5). The
    piece drops only when its 1/4, 1/2 and 3/4 points are all ON.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    adapt = BRepAdaptor_Curve(edge)
    first, last = adapt.FirstParameter(), adapt.LastParameter()
    tol_mm = max(POINT_MATCH_M * _MM, 1.0e-7)
    return all(
        _point_on_face_boundary(
            adapt.Value(first + frac * (last - first)), occ_face, tol_mm)
        for frac in (0.25, 0.5, 0.75))


def _point_on_face_boundary(point, occ_face, tol_mm) -> bool:
    from OCC.Core.BRepClass import BRepClass_FaceClassifier
    from OCC.Core.TopAbs import TopAbs_ON

    try:
        classifier = BRepClass_FaceClassifier()
        classifier.Perform(occ_face, point, tol_mm)
        return classifier.State() == TopAbs_ON
    except RuntimeError:
        pass
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepTopAdaptor import BRepTopAdaptor_FClass2d
        from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnSurf
        from OCC.Core.gp import gp_Pnt2d

        surf = BRep_Tool.Surface(occ_face)
        projector = GeomAPI_ProjectPointOnSurf(point, surf)
        if projector.NbPoints() < 1:
            return False
        u, v = projector.LowerDistanceParameters()
        state = BRepTopAdaptor_FClass2d(occ_face, tol_mm).Perform(
            gp_Pnt2d(float(u), float(v)))
        return state == TopAbs_ON
    except (RuntimeError, TypeError, ValueError):
        return False


def _geom_of_edge(edge):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    try:
        got = BRep_Tool.Curve(edge)
        if isinstance(got, (tuple, list)) and got:
            got = got[0]
        if got is not None:
            return got
    except (RuntimeError, TypeError, ValueError):
        pass
    adapt = BRepAdaptor_Curve(edge)
    geom_adapt = adapt.Curve()
    getter = getattr(geom_adapt, 'Curve', None)
    if callable(getter):
        try:
            return getter()
        except RuntimeError:
            return None
    return geom_adapt


def _project_point_on_carrier(point, carrier):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnCurve

    geom = _geom_of_edge(carrier)
    if geom is not None:
        try:
            projector = GeomAPI_ProjectPointOnCurve(point, geom)
            if projector.NbPoints() >= 1:
                return float(projector.LowerDistanceParameter())
        except (RuntimeError, TypeError, ValueError):
            pass
    adapt = BRepAdaptor_Curve(carrier)
    first = float(adapt.FirstParameter())
    last = float(adapt.LastParameter())
    best_t, best_d = first, None
    for i in range(33):
        t = first + (last - first) * i / 32.0
        dist = point.Distance(adapt.Value(t))
        if best_d is None or dist < best_d:
            best_t, best_d = t, dist
    return best_t


def _piece_params_on_carrier(piece, carrier):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    adapt = BRepAdaptor_Curve(piece)
    t0 = _project_point_on_carrier(adapt.Value(adapt.FirstParameter()), carrier)
    t1 = _project_point_on_carrier(adapt.Value(adapt.LastParameter()), carrier)
    carrier_adapt = BRepAdaptor_Curve(carrier)
    if not carrier_adapt.IsPeriodic():
        return (min(t0, t1), max(t0, t1))
    first = float(carrier_adapt.FirstParameter())
    period = float(carrier_adapt.Period())

    def _wrap(t):
        return first + ((t - first) % period)

    t0, t1 = _wrap(t0), _wrap(t1)
    mid = adapt.Value(0.5 * (adapt.FirstParameter() + adapt.LastParameter()))
    tm = _wrap(_project_point_on_carrier(mid, carrier))
    lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
    if lo <= tm <= hi:
        t0, t1 = lo, hi
    else:
        t0, t1 = hi, lo + period
    if t1 <= t0:
        t1 = t0 + period
    return (t0, t1)


def _carrier_points_touch(carrier, t_hi, t_lo) -> bool:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    if t_lo <= t_hi:
        return True
    adapt = BRepAdaptor_Curve(carrier)
    return adapt.Value(t_hi).Distance(adapt.Value(t_lo)) / _MM <= POINT_MATCH_M


def _iso_to_edge(curve, first=None, last=None):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge

    if curve is None:
        return None
    try:
        if first is not None and last is not None:
            built = BRepBuilderAPI_MakeEdge(curve, first, last)
        else:
            built = BRepBuilderAPI_MakeEdge(curve)
        if built.IsDone():
            return built.Edge()
    except Exception:
        return None
    return None


def _edges_to_curves(edges, frame, *, required=False) -> tuple:
    out = []
    failed = 0
    for item in edges or ():
        if isinstance(item, tuple):
            edge, projected = item
        else:
            edge, projected = item, False
        try:
            curve = _edge_to_curve(edge, frame, projected=projected)
        except LinkedError:
            raise
        except Exception:
            curve = None
        if curve is None:
            failed += 1
            continue
        out.append(curve)
    return tuple(out), failed


def _edge_to_curve(edge, frame, *, projected=False):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierCurve, GeomAbs_BSplineCurve, GeomAbs_Circle,
        GeomAbs_Ellipse, GeomAbs_Line,
    )

    try:
        adapt = BRepAdaptor_Curve(edge)
        kind = adapt.GetType()
        first, last = adapt.FirstParameter(), adapt.LastParameter()
        p0 = adapt.Value(first)
        p1 = adapt.Value(last)
        if edge.Orientation() == TopAbs_REVERSED:
            first, last = last, first
            p0, p1 = p1, p0
    except Exception:
        return None
    if not projected:
        mid = adapt.Value(0.5 * (first + last))
        projected = not _on_plane(
            frame, _from_mm((mid.X(), mid.Y(), mid.Z())))
    uv0 = _occ_to_uv(frame, p0, projected)
    uv1 = _occ_to_uv(frame, p1, projected)
    if uv0 is None or uv1 is None:
        return None
    if kind == GeomAbs_Line:
        if _span(uv0, uv1) < POINT_MATCH_M:
            return None
        return LinkedCurve(kind='line', start=uv0, end=uv1, points_si=(uv0, uv1))
    if kind == GeomAbs_Circle:
        return _circle_to_curve(
            adapt, frame, uv0, uv1, last - first, projected=projected)
    if kind == GeomAbs_Ellipse:
        return _ellipse_to_curve(
            adapt, frame, uv0, uv1, last - first, projected=projected)
    if kind in (GeomAbs_BSplineCurve, GeomAbs_BezierCurve):
        return _bspline_to_curve(adapt, frame, projected=projected)
    converted = _adaptor_as_bspline(adapt, frame, projected=projected)
    if converted is not None:
        return converted
    return None


def _circle_to_curve(adapt, frame, uv0, uv1, param_span, *, projected=False):
    circ = adapt.Circle()
    loc = circ.Location()
    axis = circ.Axis().Direction()
    radius = float(circ.Radius()) / _MM
    if radius < POINT_MATCH_M:
        return None
    center = _occ_to_uv(frame, loc, projected)
    if center is None:
        return None
    axis_dir = (axis.X(), axis.Y(), axis.Z())
    if projected:
        align = abs(axis_dir[2])
    else:
        align = abs(_dot(axis_dir, frame.normal))
    if align < 1.0e-6:
        if _span(uv0, uv1) < POINT_MATCH_M:
            return None
        return LinkedCurve(kind='line', start=uv0, end=uv1, points_si=(uv0, uv1))
    if align < _AXIS_ALIGN:
        return _bspline_to_curve(adapt, frame, projected=projected)
    start_ang = math.atan2(uv0[1] - center[1], uv0[0] - center[0])
    if _is_full_period(param_span):
        return LinkedCurve(
            kind='circle', center=center, radius=radius, closed=True)
    end_ang = math.atan2(uv1[1] - center[1], uv1[0] - center[0])
    sweep = _signed_sweep(start_ang, end_ang, param_span)
    if abs(sweep) < _MIN_SWEEP_RAD:
        return None
    return LinkedCurve(
        kind='arc', center=center, radius=radius,
        start_angle=start_ang, sweep=sweep,
    )


def _ellipse_to_curve(adapt, frame, uv0, uv1, param_span, *, projected=False):
    elips = adapt.Ellipse()
    loc = elips.Location()
    axis = elips.Axis().Direction()
    major = float(elips.MajorRadius()) / _MM
    minor = float(elips.MinorRadius()) / _MM
    if major < POINT_MATCH_M or minor < POINT_MATCH_M:
        return None
    center = _occ_to_uv(frame, loc, projected)
    if center is None:
        return None
    axis_dir = (axis.X(), axis.Y(), axis.Z())
    if projected:
        align = abs(axis_dir[2])
    else:
        align = abs(_dot(axis_dir, frame.normal))
    if align < 1.0e-6:
        if _span(uv0, uv1) < POINT_MATCH_M:
            return None
        return LinkedCurve(kind='line', start=uv0, end=uv1, points_si=(uv0, uv1))
    if align < _AXIS_ALIGN or not _is_full_period(param_span):
        return _adaptor_as_bspline(adapt, frame, projected=projected)
    xdir = elips.XAxis().Direction()
    if projected:
        angle = math.atan2(xdir.Y(), xdir.X())
    else:
        world = (xdir.X(), xdir.Y(), xdir.Z())
        uv_x = _dot(world, frame.ax_x)
        uv_y = _dot(world, frame.ax_y)
        angle = math.atan2(uv_y, uv_x)
    return LinkedCurve(
        kind='ellipse', center=center, major=major, minor=minor,
        angle=angle, closed=True,
    )


def _is_full_period(param_span) -> bool:
    return abs(abs(float(param_span)) - _TWO_PI) <= _MIN_SWEEP_RAD


def _adaptor_as_bspline(adapt, frame, *, projected=False):
    try:
        from OCC.Core.Geom import Geom_TrimmedCurve
        from OCC.Core.GeomConvert import geomconvert
        # Edge Location() is identity on HLR and section edges; the
        # adaptor's curve is already in the working frame.
        handle = adapt.Curve().Curve()
        first = float(adapt.FirstParameter())
        last = float(adapt.LastParameter())
        if first > last:
            first, last = last, first
        try:
            trimmed = Geom_TrimmedCurve(handle, first, last)
            bs = geomconvert.CurveToBSplineCurve(trimmed)
        except Exception:
            bs = geomconvert.CurveToBSplineCurve(handle)
    except Exception:
        return None
    if bs is None:
        return None

    class _Adapt:
        def BSpline(self):
            return bs

        def Curve(self):
            return self

        def IsPeriodic(self):
            return bool(bs.IsPeriodic())

        def IsClosed(self):
            return bool(bs.IsClosed())

        def FirstParameter(self):
            return float(bs.FirstParameter())

        def LastParameter(self):
            return float(bs.LastParameter())

        def Value(self, t):
            return bs.Value(t)

    return _bspline_to_curve(_Adapt(), frame, projected=projected)


def _bspline_to_curve(adapt, frame, *, projected=False):
    bs = None
    try:
        bs = adapt.BSpline()
    except Exception:
        bs = None
    if bs is None:
        try:
            from OCC.Core.GeomConvert import geomconvert
            handle = adapt.Curve().Curve()
            bs = geomconvert.CurveToBSplineCurve(handle)
        except Exception:
            return None
    if bs is None:
        return None
    poles = []
    for index in range(1, int(bs.NbPoles()) + 1):
        pole = bs.Pole(index)
        uv = _occ_to_uv(frame, pole, projected)
        if uv is None:
            return None
        poles.append(uv)
    if len(poles) < 2:
        return None
    knots = tuple(float(bs.Knot(i)) for i in range(1, int(bs.NbKnots()) + 1))
    mults = tuple(
        int(bs.Multiplicity(i)) for i in range(1, int(bs.NbKnots()) + 1))
    line = _collinear_line(poles)
    if line is not None:
        return line
    sampled = _sampled_circle(adapt, frame, projected=projected)
    if sampled is not None:
        return sampled
    return LinkedCurve(
        kind='bspline',
        poles=tuple(poles),
        knots=knots,
        multiplicities=mults,
        degree=int(bs.Degree()),
        periodic=bool(bs.IsPeriodic()),
        closed=bool(bs.IsPeriodic()),
    )


def _sampled_circle(adapt, frame, *, projected=False):
    """Circle or arc only when sampled curve points lie on one circle.

    Control poles are not used. HLR often emits a circular fillet as a
    B-spline; this recovers it when every sample is on the circumcircle
    of three samples, within :data:`_CIRCLE_FIT_M`.
    """
    try:
        first, last = adapt.FirstParameter(), adapt.LastParameter()
    except Exception:
        return None
    span = last - first
    if abs(span) < _MIN_SWEEP_RAD:
        return None
    count = 17
    uvs = []
    for index in range(count):
        try:
            pnt = adapt.Value(first + span * index / (count - 1))
        except Exception:
            return None
        uv = _occ_to_uv(frame, pnt, projected)
        if uv is None:
            return None
        uvs.append(uv)
    mid = uvs[count // 2]
    fitted = _circle_through_points(uvs[0], mid, uvs[-1])
    if fitted is None:
        return None
    cx, cy, radius = fitted
    if radius < POINT_MATCH_M:
        return None
    if any(abs(_span(uv, (cx, cy)) - radius) > _CIRCLE_FIT_M for uv in uvs):
        return None
    try:
        mid_span = adapt.Value(first + 0.5 * span)
        mid_uv = _occ_to_uv(frame, mid_span, projected)
        if mid_uv is None or abs(_span(mid_uv, (cx, cy)) - radius) > _CIRCLE_FIT_M:
            return None
    except Exception:
        return None
    if _is_full_period(span):
        return LinkedCurve(
            kind='circle', center=(cx, cy), radius=radius, closed=True)
    start_ang = math.atan2(uvs[0][1] - cy, uvs[0][0] - cx)
    end_ang = math.atan2(uvs[-1][1] - cy, uvs[-1][0] - cx)
    sweep = _signed_sweep(start_ang, end_ang, span)
    if abs(sweep) < _MIN_SWEEP_RAD:
        return None
    return LinkedCurve(
        kind='arc', center=(cx, cy), radius=radius,
        start_angle=start_ang, sweep=sweep,
    )


def _circle_through_points(a, b, c):
    ax, ay = a
    bx, by = b
    cx, cy = c
    denom = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(denom) < POINT_MATCH_M:
        return None
    ux = (
        (ax * ax + ay * ay) * (by - cy)
        + (bx * bx + by * by) * (cy - ay)
        + (cx * cx + cy * cy) * (ay - by)
    ) / denom
    uy = (
        (ax * ax + ay * ay) * (cx - bx)
        + (bx * bx + by * by) * (ax - cx)
        + (cx * cx + cy * cy) * (bx - ax)
    ) / denom
    return (ux, uy, math.hypot(ax - ux, ay - uy))


def _merge_collinear_curves(curves):
    """Join collinear lines only at degree-2 vertices, never a T-junction."""
    items = [_as_one_curve(curve) for curve in curves]
    lines = [curve for curve in items if curve.kind == 'line']
    others = [curve for curve in items if curve.kind != 'line']
    changed = True
    while changed:
        changed = False
        degree = _endpoint_degree(lines, others)
        nxt = []
        skip = set()
        for i, first in enumerate(lines):
            if i in skip:
                continue
            current = first
            for j in range(i + 1, len(lines)):
                if j in skip:
                    continue
                shared = _shared_line_end(current, lines[j])
                if shared is None or degree.get(_end_key(shared), 0) != 2:
                    continue
                joined = _join_collinear_lines(current, lines[j])
                if joined is None:
                    continue
                current = joined
                skip.add(j)
                changed = True
            nxt.append(current)
        lines = nxt
    return tuple(lines + others)


def _end_key(point):
    return (
        round(float(point[0]) / _MERGE_LINE_M),
        round(float(point[1]) / _MERGE_LINE_M),
    )


def _curve_ends(curve):
    curve = _as_one_curve(curve)
    if curve.kind == 'line':
        return (curve.start, curve.end)
    if curve.kind == 'arc':
        cx, cy = curve.center
        radius = float(curve.radius)
        start = float(curve.start_angle)
        end = start + float(curve.sweep)
        return (
            (cx + radius * math.cos(start), cy + radius * math.sin(start)),
            (cx + radius * math.cos(end), cy + radius * math.sin(end)),
        )
    if curve.kind == 'bspline' and curve.poles and not (
            curve.closed or curve.periodic):
        return (curve.poles[0], curve.poles[-1])
    if curve.points_si and not curve.closed:
        return (curve.points_si[0], curve.points_si[-1])
    return ()


def _endpoint_degree(lines, others):
    counts = {}
    for curve in list(lines) + list(others):
        for point in _curve_ends(curve):
            key = _end_key(point)
            counts[key] = counts.get(key, 0) + 1
    return counts


def _shared_line_end(a, b):
    for point in (a.start, a.end):
        for other in (b.start, b.end):
            if _span(point, other) <= _MERGE_LINE_M:
                return point
    return None


def _join_collinear_lines(a, b):
    shared = False
    for p in (a.start, a.end):
        for q in (b.start, b.end):
            if _span(p, q) <= _MERGE_LINE_M:
                shared = True
                break
        if shared:
            break
    if not shared:
        return None
    for point in (b.start, b.end):
        if _distance_to_infinite_line(point, a.start, a.end) > _MERGE_LINE_M:
            return None
    pts = (a.start, a.end, b.start, b.end)
    best = (pts[0], pts[1])
    best_d = _span(*best)
    for i, p in enumerate(pts):
        for q in pts[i + 1:]:
            dist = _span(p, q)
            if dist > best_d:
                best = (p, q)
                best_d = dist
    if best_d < POINT_MATCH_M:
        return None
    return LinkedCurve(kind='line', start=best[0], end=best[1], points_si=best)


def _distance_to_infinite_line(point, start, end):
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length = math.hypot(dx, dy)
    if length <= POINT_MATCH_M:
        return _span(point, start)
    return abs((point[0] - start[0]) * dy - (point[1] - start[1]) * dx) / length


def _collinear_line(poles):
    if len(poles) < 2:
        return None
    start, end = poles[0], poles[-1]
    if _span(start, end) < POINT_MATCH_M:
        return None
    for point in poles:
        if _distance_to_segment(point, start, end) > _COLLINEAR_M:
            return None
    return LinkedCurve(
        kind='line', start=start, end=end, points_si=(start, end))


def _distance_to_segment(point, start, end):
    x, y = point
    x0, y0 = start
    x1, y1 = end
    dx, dy = x1 - x0, y1 - y0
    span = math.hypot(dx, dy)
    if span <= POINT_MATCH_M:
        return math.hypot(x - x0, y - y0)
    t = ((x - x0) * dx + (y - y0) * dy) / (span * span)
    t = min(1.0, max(0.0, t))
    return math.hypot(x - (x0 + t * dx), y - (y0 + t * dy))


def _iter_edges(shape):
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    if shape is None:
        return ()
    try:
        if shape.IsNull():
            return ()
    except Exception:
        pass
    edges = []
    walk = TopExp_Explorer(shape, TopAbs_EDGE)
    while walk.More():
        edges.append(topods.Edge(walk.Current()))
        walk.Next()
    return tuple(edges)


def _as_compound(shapes):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def _occ_available() -> bool:
    try:
        import OCC.Core.BRepAlgoAPI  # noqa: F401
    except ImportError:
        return False
    return True


def _try_named_face(part, ident):
    finder = getattr(part, 'named_face', None)
    if not callable(finder):
        return None
    try:
        return finder(ident)
    except Exception:
        return None


def _feature(part, name):
    getter = getattr(part, 'get_feature', None)
    if not callable(getter) or not name:
        return None
    try:
        return getter(name)
    except Exception:
        return None


def _source_node(part, ident):
    node = _feature(part, ident)
    if node is not None:
        return node
    face = _try_named_face(part, ident)
    if face is not None:
        created = getattr(face, 'created_by', None)
        node = _feature(part, created)
        if node is not None:
            return node
    stem = str(ident).split('.', 1)[0]
    if stem and stem != ident:
        return _feature(part, stem)
    return None


def _source_status(part, ident) -> str:
    if part is None:
        return 'missing'
    if callable(getattr(part, 'resolve_linked_curves', None)):
        return 'ok'
    node = _source_node(part, ident)
    if node is None:
        return 'missing'
    if getattr(node, 'suppressed', False):
        return 'suppressed'
    return 'ok'


def _sketch_feature(part, sketch):
    if sketch is None:
        return None, None
    for index, node in enumerate(getattr(part, '_features', ()) or ()):
        if getattr(node, 'kind', None) != 'sketch':
            continue
        held = (getattr(node, 'params', None) or {}).get('sketch')
        if held is sketch:
            return index, node
    return None, None


def _refuse_cycle_or_order(part, sketch, ident, op) -> None:
    if part is None or sketch is None:
        return
    sk_index, sk_node = _sketch_feature(part, sketch)
    src = _source_node(part, ident)
    if src is None:
        return
    consumed = (getattr(src, 'params', None) or {}).get('sketch')
    sketch_name = getattr(sk_node, 'name', None) or getattr(sketch, 'name', None)
    if (consumed is sketch
            or consumed == sketch_name
            or getattr(consumed, 'name', None) == sketch_name
            or src is sk_node):
        raise LinkedError(
            LINKED_CYCLE.format(op=op, ident=ident), code='cycle')
    if sk_index is None:
        return
    try:
        src_index = list(part._features).index(src)
    except (ValueError, AttributeError):
        return
    if src_index > sk_index:
        raise LinkedError(
            LINKED_ORDER.format(op=op, ident=ident), code='order')


def _linked_sketches(part) -> list:
    found = []
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'kind', None) != 'sketch':
            continue
        sketch = (getattr(node, 'params', None) or {}).get('sketch')
        if sketch is None or not linked_entities(sketch):
            continue
        found.append(sketch)
    return found


def _rerun_downstream(part):
    """Rebuild solids from the committed sketches and keep the result."""
    store = getattr(part, '_face_registry_store', None)
    if store is not None:
        for attr in ('_cached_compound', '_cached_match_bundle'):
            if hasattr(store, attr):
                setattr(store, attr, None)
        faces = getattr(store, '_faces', None)
        if isinstance(faces, dict):
            for face in faces.values():
                if hasattr(face, '_cached_matched_occ_faces'):
                    face._cached_matched_occ_faces = None
    if not _occ_available():
        return None
    from kenforma.export._step.errors import ExportUnavailableError
    from kenforma.export.step import FeatureEvaluator
    try:
        compound, _solids = FeatureEvaluator(part, posed=False).evaluate()
    except ExportUnavailableError:
        return None
    if store is not None:
        store._cached_compound = compound
    return compound


def _sketch_frame(sketch):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    plane = getattr(sketch, '_plane_obj', None) or getattr(sketch, '_plane', None)
    frame = sketch_plane_frame(plane)
    if frame is None:
        raise LinkedError(
            'the sketch plane is not available.', code='no_plane')
    return frame


def _world_to_uv(frame, xyz):
    point = _xyz(xyz)
    if point is None:
        return None
    rel = _sub(point, frame.origin)
    return (_dot(rel, frame.ax_x), _dot(rel, frame.ax_y))


def _occ_to_uv(frame, pnt, projected):
    if projected:
        return (float(pnt.X()) / _MM, float(pnt.Y()) / _MM)
    return _world_to_uv(frame, _from_mm((pnt.X(), pnt.Y(), pnt.Z())))


def _on_plane(frame, world) -> bool:
    return abs(_dot(_sub(world, frame.origin), frame.normal)) <= POINT_MATCH_M


def _to_mm(point):
    return (float(point[0]) * _MM, float(point[1]) * _MM, float(point[2]) * _MM)


def _from_mm(point):
    return (float(point[0]) / _MM, float(point[1]) / _MM, float(point[2]) / _MM)


def _xyz(point):
    if point is None:
        return None
    try:
        triple = (float(point[0]), float(point[1]), float(point[2]))
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in triple):
        return None
    return triple


def _sub(a, b):
    return (float(a[0]) - float(b[0]),
            float(a[1]) - float(b[1]),
            float(a[2]) - float(b[2]))


def _dot(a, b) -> float:
    return (float(a[0]) * float(b[0])
            + float(a[1]) * float(b[1])
            + float(a[2]) * float(b[2]))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _norm(vec) -> float:
    return math.sqrt(_dot(vec, vec))


def _span(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def _signed_sweep(start, end, param_span) -> float:
    delta = (end - start + math.pi) % _TWO_PI - math.pi
    if param_span < 0 and delta > 0:
        delta -= _TWO_PI
    if param_span > 0 and delta < 0:
        delta += _TWO_PI
    if abs(delta) < _MIN_SWEEP_RAD and abs(param_span) > math.pi:
        return math.copysign(_TWO_PI, param_span or 1.0)
    return delta


def _validate_curves(curves, op) -> None:
    if not curves:
        raise LinkedError(DEGENERATE.format(op=op), code='degenerate')
    for curve in curves:
        item = _as_one_curve(curve)
        if item.kind == 'line':
            if (len(item.start) != 2 or len(item.end) != 2
                    or _span(item.start, item.end) < POINT_MATCH_M):
                raise LinkedError(DEGENERATE.format(op=op), code='degenerate')
        elif item.kind == 'circle':
            if len(item.center) != 2 or item.radius < POINT_MATCH_M:
                raise LinkedError(DEGENERATE.format(op=op), code='degenerate')
        elif item.kind == 'arc':
            if (len(item.center) != 2 or item.radius < POINT_MATCH_M
                    or abs(item.sweep) < _MIN_SWEEP_RAD):
                raise LinkedError(DEGENERATE.format(op=op), code='degenerate')
        elif item.kind == 'ellipse':
            if (len(item.center) != 2 or item.major < POINT_MATCH_M
                    or item.minor < POINT_MATCH_M):
                raise LinkedError(DEGENERATE.format(op=op), code='degenerate')
        elif item.kind == 'bspline':
            if len(item.poles) < 2:
                raise LinkedError(DEGENERATE.format(op=op), code='degenerate')
        elif len(item.points_si) < 2:
            raise LinkedError(DEGENERATE.format(op=op), code='degenerate')


def _same_kind(entity, curve) -> bool:
    curve = _as_one_curve(curve)
    typ = type(entity).__name__
    if curve.kind == 'line':
        return typ == 'SketchLine'
    if curve.kind == 'circle':
        return typ == 'SketchCircle'
    if curve.kind == 'arc':
        return typ == 'SketchArc'
    if curve.kind == 'ellipse':
        return typ == 'SketchEllipse'
    if curve.kind == 'bspline':
        return typ == 'SketchCurve' and getattr(entity, '_form', None) == 'bspline'
    return typ == 'SketchCurve'


def _entity_name(name, index, count):
    if not name:
        return None
    if count == 1:
        return name
    if index == 0:
        return name
    return f'{name}_{index + 1}'


def _drop_entity(sketch, entity) -> None:
    owned = []
    if hasattr(entity, '_start'):
        owned.append(entity._start)
    if hasattr(entity, '_end'):
        owned.append(entity._end)
    if hasattr(entity, '_center'):
        owned.append(entity._center)
    if entity in getattr(sketch, '_entities', ()):
        sketch._entities.remove(entity)
    held = [entity]
    held.extend(p for p in owned if p is not None)
    constraints = getattr(sketch, '_constraints', None)
    if isinstance(constraints, list):
        sketch._constraints[:] = [
            expr for expr in constraints
            if not any(_constraint_names(expr, item) for item in held)
        ]
    for store_name in (
        '_lines', '_arcs', '_circles', '_curves', '_ellipses',
        '_polylines', '_constructions', '_texts',
    ):
        store = getattr(sketch, store_name, None)
        if not isinstance(store, dict):
            continue
        for key, value in list(store.items()):
            if value is entity:
                del store[key]
    used = {id(item) for item in sketch._entities}
    for extra in getattr(sketch, '_entities', ()):
        for attr in ('_start', '_end', '_center'):
            point = getattr(extra, attr, None)
            if point is not None:
                used.add(id(point))
    points = getattr(sketch, '_points', None)
    if isinstance(points, dict):
        for point in owned:
            if point is None or id(point) in used:
                continue
            if point in sketch._entities:
                sketch._entities.remove(point)
            for key, value in list(points.items()):
                if value is point:
                    del points[key]


def _entity_is_constrained(sketch, entity) -> bool:
    """True when a user constraint names this entity or an authored point."""
    held = [entity]
    for attr in ('_start', '_end', '_center'):
        point = getattr(entity, attr, None)
        if point is not None:
            held.append(point)
    constraints = getattr(sketch, '_constraints', None) or ()
    return any(
        any(_constraint_names(expr, item) for item in held)
        for expr in constraints
    )


def _constraint_names(expr, entity) -> bool:
    """True when ``expr`` (including a compound tree) names ``entity``."""
    seen = set()

    def walk(item) -> bool:
        ident = id(item)
        if ident in seen:
            return False
        seen.add(ident)
        if item is entity:
            return True
        if item is None or isinstance(item, (str, bytes, bool, int, float, complex)):
            return False
        if isinstance(item, dict):
            return any(walk(value) for value in item.values())
        if isinstance(item, (list, tuple, set, frozenset)):
            return any(walk(value) for value in item)
        if type(item).__name__ == 'ConstraintExpr' or (
                hasattr(item, 'lhs') or hasattr(item, 'rhs')
                or hasattr(item, 'params')):
            return (
                walk(getattr(item, 'lhs', None))
                or walk(getattr(item, 'rhs', None))
                or walk(getattr(item, 'value', None))
                or walk(getattr(item, 'params', None))
            )
        return False

    return walk(expr)


def _move_point(point, xy) -> None:
    if point is None or xy is None or len(xy) != 2:
        return
    point._x_si = float(xy[0])
    point._y_si = float(xy[1])


def _apply_points_form(entity, points, closed) -> None:
    pts = np.asarray(points, dtype=float)
    if pts.ndim != 2 or pts.shape[0] < 2 or pts.shape[1] != 2:
        raise LinkedError(
            DEGENERATE.format(op=getattr(entity, 'link_kind', 'curve')),
            code='degenerate')
    scale = float(entity._length_to_si(1.0))
    if scale <= 0.0:
        scale = 1.0
    entity._points = pts / scale
    entity._n = int(pts.shape[0])
    entity._closed = bool(closed)
    if hasattr(entity, 'invalidate_cache'):
        entity.invalidate_cache()


def _circle_samples(curve, n=32) -> tuple:
    cx, cy = curve.center
    pts = []
    for i in range(n):
        ang = _TWO_PI * i / n
        pts.append((
            cx + curve.radius * math.cos(ang),
            cy + curve.radius * math.sin(ang),
        ))
    return tuple(pts)


def _arc_samples(curve, n=16) -> tuple:
    cx, cy = curve.center
    pts = []
    for i in range(n + 1):
        ang = curve.start_angle + curve.sweep * i / n
        pts.append((
            cx + curve.radius * math.cos(ang),
            cy + curve.radius * math.sin(ang),
        ))
    return tuple(pts)


def _ellipse_samples(curve, n=32) -> tuple:
    cx, cy = curve.center
    cos_t, sin_t = math.cos(curve.angle), math.sin(curve.angle)
    pts = []
    for i in range(n):
        ang = _TWO_PI * i / n
        x = curve.major * math.cos(ang)
        y = curve.minor * math.sin(ang)
        pts.append((
            cx + x * cos_t - y * sin_t,
            cy + x * sin_t + y * cos_t,
        ))
    return tuple(pts)


def _dedup_curves(curves) -> tuple:
    seen = set()
    out = []
    for curve in curves:
        key = _curve_key(curve)
        if key in seen:
            continue
        seen.add(key)
        out.append(curve)
    return tuple(out)


def _curve_key(curve) -> tuple:
    curve = _as_one_curve(curve)
    if curve.kind == 'line':
        a, b = curve.start, curve.end
        if a > b:
            a, b = b, a
        return ('line', _rounded(a), _rounded(b))
    if curve.kind == 'circle':
        return ('circle', _rounded(curve.center), round(curve.radius, 9))
    if curve.kind == 'arc':
        return (
            'arc', _rounded(curve.center), round(curve.radius, 9),
            round(curve.start_angle, 9), round(curve.sweep, 9),
        )
    if curve.kind == 'ellipse':
        return (
            'ellipse', _rounded(curve.center),
            round(curve.major, 9), round(curve.minor, 9),
            round(curve.angle, 9),
        )
    if curve.kind == 'bspline':
        return ('bspline', tuple(_rounded(p) for p in curve.poles))
    return ('poly', tuple(_rounded(p) for p in curve.points_si), curve.closed)


def _rounded(xy) -> tuple:
    return (round(float(xy[0]), 9), round(float(xy[1]), 9))


def _attach_exact_dump(entity, rec) -> None:
    typ = type(entity).__name__
    if typ == 'SketchLine':
        rec['start_si'] = [float(entity.start.x), float(entity.start.y)]
        rec['end_si'] = [float(entity.end.x), float(entity.end.y)]
    elif typ == 'SketchCircle':
        rec['center_si'] = [float(entity.center.x), float(entity.center.y)]
        rec['radius_si'] = float(entity.radius)
    elif typ == 'SketchArc':
        rec['center_si'] = [float(entity.center.x), float(entity.center.y)]
        rec['radius_si'] = float(entity.radius)
        rec['start_rad'] = float(entity.start_angle)
        rec['sweep_rad'] = float(entity.sweep_angle)
    elif typ == 'SketchEllipse':
        rec['center_si'] = [float(entity.center.x), float(entity.center.y)]
        rec['major_si'] = float(entity.semi_major)
        rec['minor_si'] = float(entity.semi_minor)
        rec['angle_rad'] = float(entity.angle_rad)
    poles = getattr(entity, '_poles_si', None)
    if poles:
        rec['poles_si'] = [[float(x), float(y)] for x, y in poles]
        rec['knots'] = [float(v) for v in getattr(entity, '_knots', ()) or ()]
        rec['multiplicities'] = [
            int(v) for v in getattr(entity, '_multiplicities', ()) or ()]
        rec['degree'] = int(getattr(entity, '_degree', 0) or 0)
        rec['periodic'] = bool(getattr(entity, '_periodic', False))


def _restore_exact(entity, rec) -> None:
    if rec.get('center_si') and hasattr(entity, '_center'):
        _move_point(entity._center, rec['center_si'])
    if rec.get('radius_si') is not None and hasattr(entity, '_radius_si'):
        entity._radius_si = float(rec['radius_si'])
    if rec.get('start_rad') is not None and hasattr(entity, '_start_rad'):
        entity._start_rad = float(rec['start_rad'])
    if rec.get('sweep_rad') is not None and hasattr(entity, '_sweep_rad'):
        entity._sweep_rad = float(rec['sweep_rad'])
    if rec.get('major_si') is not None and hasattr(entity, '_semi_major'):
        entity._semi_major = float(rec['major_si'])
    if rec.get('minor_si') is not None and hasattr(entity, '_semi_minor'):
        entity._semi_minor = float(rec['minor_si'])
    if rec.get('angle_rad') is not None and hasattr(entity, '_angle_rad'):
        entity._angle_rad = float(rec['angle_rad'])
    if rec.get('poles_si'):
        entity._form = 'bspline'
        entity._poles_si = tuple(
            (float(row[0]), float(row[1])) for row in rec['poles_si'])
        entity._knots = tuple(float(v) for v in rec.get('knots') or ())
        entity._multiplicities = tuple(
            int(v) for v in rec.get('multiplicities') or ())
        entity._degree = int(rec.get('degree') or 0)
        entity._periodic = bool(rec.get('periodic', False))
        if hasattr(entity, 'invalidate_cache'):
            entity.invalidate_cache()
