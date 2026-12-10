"""
kenforma.assembly.explode
=========================
Named explode views for an assembly.

An explode view is authored state: ordered steps that translate named
instances along a direction (or radially) by a length. It is stored
beside the mates, not in them. Applying a view writes a world-space
translation overlay on each instance; ``PartInstance.transform`` stays
the mate-solved pose. Clearing the view drops the overlay, so the
solved transforms come back bit-for-bit.

The viewport reads :func:`instance_display_transform` (solved pose plus
the overlay). STEP and drawing HLR read the solved pose by default;
exploded placement is ``exploded=True`` or ``explode_view=`` only.
Clash and the mate solver keep reading ``transform``.

A radial step measures direction from each instance's world
bounding-box centre (falling back to the frame origin when the
part has no box), not from the insert origin. Corner-origin plates
therefore do not collapse onto a nearby fastener.
"""

from __future__ import annotations

import hashlib
import logging
import math
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pint


_ZERO = 1e-12
_HASH_VERSION = 1
_PAINT_WARNED: set = set()
_TWEEN_WARNED: set = set()
_LOG = logging.getLogger('kenforma.assembly.explode')


class ExplodeError(ValueError):
    """Refusal for an explode view or step.

    ``code`` is the stable contract. The sentence is for a human.
    """

    UNKNOWN_INSTANCE = 'unknown_instance'
    ZERO_DIRECTION = 'zero_direction'
    UNKNOWN_VIEW = 'unknown_view'
    DUPLICATE_VIEW = 'duplicate_view'
    EMPTY_INSTANCES = 'empty_instances'
    UNKNOWN_MODE = 'unknown_mode'
    NO_MATE_AXIS = 'no_mate_axis'
    INVALID_DISTANCE = 'invalid_distance'
    BARE_CENTER = 'bare_center'

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ExplodeStep:
    """One ordered translation of a named instance set.

    ``direction`` is a unit vector when the step is not radial.
    ``radial`` moves each instance away from ``center`` (or the
    centroid of the named instances' world bounding-box centres)
    by ``distance_si``. ``axis``, when set on a radial step, drops
    the component along that axis so the motion is in the
    perpendicular plane.
    """

    instances: tuple[str, ...]
    distance_si: float
    direction: Optional[tuple[float, float, float]] = None
    radial: bool = False
    axis: Optional[tuple[float, float, float]] = None
    center: Optional[tuple[float, float, float]] = None
    name: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'instances': list(self.instances),
            'distance_si': float(self.distance_si),
            'direction': None if self.direction is None else list(self.direction),
            'radial': bool(self.radial),
            'axis': None if self.axis is None else list(self.axis),
            'center': None if self.center is None else list(self.center),
        }

    @classmethod
    def from_dict(cls, payload: Mapping) -> 'ExplodeStep':
        direction = payload.get('direction')
        axis = payload.get('axis')
        center = payload.get('center')
        instances = _unique_names(str(name) for name in (payload.get('instances') or ()))
        distance_si = float(payload.get('distance_si', 0.0))
        _refuse_distance(distance_si)
        return cls(
            instances=instances,
            distance_si=distance_si,
            direction=None if direction is None else _as_xyz(direction),
            radial=bool(payload.get('radial', False)),
            axis=None if axis is None else _as_xyz(axis),
            center=None if center is None else _as_xyz(center),
            name=payload.get('name'),
        )


@dataclass
class ExplodeView:
    """A named, ordered list of explode steps."""

    name: str
    steps: list[ExplodeStep] = field(default_factory=list)
    _assembly: object = field(default=None, repr=False, compare=False)

    def step(
        self,
        instances,
        *,
        distance,
        direction=None,
        radial: bool = False,
        axis=None,
        center=None,
        name: Optional[str] = None,
    ) -> 'ExplodeView':
        """Append one step and return ``self``."""
        built = build_explode_step(
            self._assembly,
            instances,
            distance=distance,
            direction=direction,
            radial=radial,
            axis=axis,
            center=center,
            name=name,
        )
        self.steps.append(built)
        _invalidate_explode_offset_cache(self._assembly)
        _bump_explode_clock(self._assembly)
        return self

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'steps': [step.to_dict() for step in self.steps],
        }

    @classmethod
    def from_dict(cls, assembly, payload: Mapping) -> 'ExplodeView':
        view = cls(name=str(payload['name']), _assembly=assembly)
        for item in payload.get('steps') or ():
            view.steps.append(ExplodeStep.from_dict(item))
        return view


def _as_xyz(value) -> tuple[float, float, float]:
    vec = np.asarray(value, dtype=np.float64).reshape(3)
    return (float(vec[0]), float(vec[1]), float(vec[2]))


def _unique_names(names: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        out.append(name)
    return tuple(out)


def _refuse_distance(distance_si: float) -> None:
    if not math.isfinite(distance_si) or distance_si <= 0.0:
        raise ExplodeError(
            ExplodeError.INVALID_DISTANCE,
            'Explode step distance must be a positive finite length.',
        )


def _to_si_length(value, *, arg: str = 'distance') -> float:
    if not isinstance(value, pint.Quantity):
        raise TypeError(
            f"ExplodeStep({arg}=...) requires a length Quantity "
            f"(e.g. 10.0 * mm), got {type(value).__name__}."
        )
    from kenforma.units import meter
    distance_si = float(value.to(meter).magnitude)
    _refuse_distance(distance_si)
    return distance_si


def _instance_names(instances) -> tuple[str, ...]:
    if instances is None:
        raise ExplodeError(
            ExplodeError.EMPTY_INSTANCES,
            'Explode step names no instances.',
        )
    if isinstance(instances, str) or (
            hasattr(instances, 'name') and not isinstance(instances, (list, tuple))):
        items: Sequence = (instances,)
    else:
        items = list(instances)
    names: list[str] = []
    for item in items:
        if isinstance(item, str):
            names.append(item)
        else:
            name = getattr(item, 'name', None)
            if not name:
                raise ExplodeError(
                    ExplodeError.EMPTY_INSTANCES,
                    'Explode step names no instances.',
                )
            names.append(str(name))
    if not names:
        raise ExplodeError(
            ExplodeError.EMPTY_INSTANCES,
            'Explode step names no instances.',
        )
    return _unique_names(names)


def _known_names(assembly) -> set[str]:
    return {inst.name for inst in getattr(assembly, 'instances', ()) or ()}


def _refuse_unknown(assembly, names: Iterable[str]) -> None:
    known = _known_names(assembly)
    for name in names:
        if name not in known:
            raise ExplodeError(
                ExplodeError.UNKNOWN_INSTANCE,
                f'Explode step names unknown instance {name!r}.',
            )


def _unit_or_refuse(direction) -> np.ndarray:
    from kenforma.assembly import _direction_vector
    if isinstance(direction, pint.Quantity):
        from kenforma.units import meter
        try:
            direction = np.asarray(direction.to(meter).magnitude, dtype=float)
        except (pint.DimensionalityError, ValueError):
            direction = np.asarray(direction.magnitude, dtype=float)
    try:
        return np.asarray(_direction_vector(direction), dtype=np.float64)
    except ValueError as exc:
        text = str(exc)
        if 'zero magnitude' in text:
            raise ExplodeError(
                ExplodeError.ZERO_DIRECTION,
                'Explode step has a zero-length direction.',
            ) from exc
        raise


def _optional_unit(value) -> Optional[tuple[float, float, float]]:
    if value is None:
        return None
    return _as_xyz(_unit_or_refuse(value))


def _optional_point(assembly, value) -> Optional[tuple[float, float, float]]:
    if value is None:
        return None
    from kenforma.units import meter
    if isinstance(value, pint.Quantity):
        vec = np.asarray(value.to(meter).magnitude, dtype=float).reshape(3)
        return _as_xyz(vec)
    if isinstance(value, (list, tuple)) and len(value) == 3:
        if all(isinstance(item, pint.Quantity) for item in value):
            vec = np.array(
                [float(item.to(meter).magnitude) for item in value],
                dtype=float,
            )
            return _as_xyz(vec)
    raise ExplodeError(
        ExplodeError.BARE_CENTER,
        'Explode step center= requires a length Quantity '
        '(e.g. (0, 0, 0) * mm). A bare tuple is not metres.',
    )


def build_explode_step(
    assembly,
    instances,
    *,
    distance,
    direction=None,
    radial: bool = False,
    axis=None,
    center=None,
    name: Optional[str] = None,
) -> ExplodeStep:
    """Validate and store one step. Does not apply it."""
    names = _instance_names(instances)
    if assembly is not None:
        _refuse_unknown(assembly, names)
    distance_si = _to_si_length(distance, arg='distance')
    if radial:
        if direction is not None:
            # A radial step's direction is implied; an explicit zero
            # still has to refuse, or a caller could sneak a bad vector
            # through as unused payload.
            _unit_or_refuse(direction)
        return ExplodeStep(
            instances=names,
            distance_si=distance_si,
            direction=None,
            radial=True,
            axis=_optional_unit(axis),
            center=_optional_point(assembly, center),
            name=name,
        )
    if direction is None:
        raise ExplodeError(
            ExplodeError.ZERO_DIRECTION,
            'Explode step has a zero-length direction.',
        )
    unit = _unit_or_refuse(direction)
    return ExplodeStep(
        instances=names,
        distance_si=distance_si,
        direction=_as_xyz(unit),
        radial=False,
        axis=_optional_unit(axis),
        center=_optional_point(assembly, center),
        name=name,
    )


def _prepared_explode_steps(assembly, steps) -> tuple[list[ExplodeStep], int]:
    """Validate every bulk spec before the view name is discoverable.

    Returns the built steps and how many came from mapping specs
    (those currently go through :meth:`ExplodeView.step` and bump
    the display clock once each). A later refusal must not have
    published a partial name.
    """
    built: list[ExplodeStep] = []
    n_mapping = 0
    for spec in steps:
        if isinstance(spec, ExplodeStep):
            if assembly is not None:
                _refuse_unknown(assembly, spec.instances)
            built.append(spec)
        else:
            payload = dict(spec)
            built.append(build_explode_step(assembly, **payload))
            n_mapping += 1
    return built, n_mapping


def explode_view(assembly, name: str, steps=None) -> ExplodeView:
    """Create or return the named view. ``steps`` authors it in one call."""
    existing = getattr(assembly, '_explode_views', None)
    if existing is None:
        assembly._explode_views = {}
        existing = assembly._explode_views
    if name in existing:
        if steps is not None:
            raise ExplodeError(
                ExplodeError.DUPLICATE_VIEW,
                f'Explode view {name!r} already exists.',
            )
        return existing[name]
    view = ExplodeView(name=name, _assembly=assembly)
    authored = 0
    if steps:
        built, authored = _prepared_explode_steps(assembly, steps)
        view.steps.extend(built)
    existing[name] = view
    for _ in range(authored):
        _invalidate_explode_offset_cache(assembly)
        _bump_explode_clock(assembly)
    return view


def apply_explode(assembly, name: str) -> None:
    """Write the overlay for ``name``. Solved transforms are not written."""
    views = getattr(assembly, '_explode_views', None) or {}
    view = views.get(name)
    if view is None:
        raise ExplodeError(
            ExplodeError.UNKNOWN_VIEW,
            f'Explode view {name!r} was not found.',
        )
    # Refuse a zero-direction or bad-distance step now, not at first draw.
    offsets = compute_explode_offsets(assembly, view)
    for inst in assembly.instances:
        inst._assembly = assembly
    _clear_explode_tween(assembly)
    assembly._active_explode = name
    assembly._explode_offset_cache = (_explode_cache_key(assembly, view), offsets)
    _PAINT_WARNED.clear()
    _bump_explode_clock(assembly)


def clear_explode(assembly) -> None:
    """Drop the overlay. Mate-solved transforms were never overwritten."""
    _clear_explode_tween(assembly)
    assembly._active_explode = None
    _invalidate_explode_offset_cache(assembly)
    _PAINT_WARNED.clear()
    _bump_explode_clock(assembly)


def _bump_explode_display(assembly) -> None:
    """Display-only generation bump. Does not flush the visibility clock."""
    assembly._explode_generation = int(
        getattr(assembly, '_explode_generation', 0)) + 1


def _bump_explode_clock(assembly) -> None:
    _bump_explode_display(assembly)
    clock = getattr(assembly, '_visibility_clock', None)
    bump = getattr(clock, 'bump', None)
    if callable(bump):
        bump()


def _clear_explode_tween(assembly) -> None:
    """Drop a display tween and flush BVH / bounds / interference.

    Abort, stop, apply, clear and load go through here. One full
    visibility-clock bump rebuilds those caches. Tween ticks keep
    using :func:`_bump_explode_display` only.
    """
    if assembly is None:
        return
    if getattr(assembly, '_explode_tween', None) is None:
        return
    assembly._explode_tween = None
    _bump_explode_clock(assembly)


def _apply_explode_fraction(assembly, name: str, t: float) -> None:
    """Private animation hook: scale ``compute_explode_offsets`` by ``t``.

    t=1 is :func:`apply_explode` and commits. t<1 writes only
    ``assembly._explode_tween = (name, t)``; ``_active_explode`` and
    the full-offset cache stay as they were. Display ticks bump
    ``_explode_generation`` only. Not a public API — not exported
    from ``kenforma.assembly``.
    """
    if not math.isfinite(t) or t < 0.0 or t > 1.0:
        raise ValueError('Explode fraction t must be in [0, 1].')
    if not isinstance(name, str) or not name:
        raise ValueError('Explode view name is empty.')
    views = getattr(assembly, '_explode_views', None) or {}
    view = views.get(name)
    if view is None:
        raise ExplodeError(
            ExplodeError.UNKNOWN_VIEW,
            f'Explode view {name!r} was not found.',
        )
    # Refuse a bad step before any write, the same as apply_explode.
    compute_explode_offsets(assembly, view)
    if t == 1.0:
        apply_explode(assembly, name)
        return
    assembly._explode_tween = (name, float(t))
    _bump_explode_display(assembly)


def compute_explode_offsets(assembly, view: ExplodeView) -> dict[str, np.ndarray]:
    """World-space translation per instance after every step, in order."""
    instances = list(getattr(assembly, 'instances', ()) or ())
    centres = {
        inst.name: _instance_geometric_centre(inst)
        for inst in instances
    }
    offsets = {inst.name: np.zeros(3, dtype=np.float64) for inst in instances}

    for step in view.steps:
        _refuse_unknown(assembly, step.instances)
        if step.radial:
            _apply_radial_step(step, centres, offsets)
        else:
            direction = np.zeros(3, dtype=np.float64) if step.direction is None else (
                np.asarray(step.direction, dtype=np.float64)
            )
            mag = float(np.linalg.norm(direction))
            if mag < _ZERO:
                raise ExplodeError(
                    ExplodeError.ZERO_DIRECTION,
                    'Explode step has a zero-length direction.',
                )
            _refuse_distance(float(step.distance_si))
            delta = (direction / mag) * float(step.distance_si)
            for name in _unique_names(step.instances):
                offsets[name] = offsets[name] + delta
        # centres stay the solved geometric centres so a later radial
        # step's vector does not depend on earlier overlays.
    return {
        name: vec for name, vec in offsets.items() if float(np.linalg.norm(vec)) > 0.0
    }


def _instance_geometric_centre(inst) -> np.ndarray:
    """World bounding-box centre of ``inst``, else the frame origin.

    Radial direction is measured from this point, not the insert
    origin. A plate whose origin sits at a corner must still explode
    from its solid centre.
    """
    T = np.asarray(getattr(inst, 'transform', np.eye(4)), dtype=np.float64)
    if getattr(T, 'shape', None) != (4, 4):
        T = np.eye(4, dtype=np.float64)
    origin = np.array(T[:3, 3], dtype=np.float64)
    part = getattr(inst, 'part', None)
    bbox = getattr(part, 'bbox_si', None) if part is not None else None
    if not callable(bbox):
        return origin
    try:
        lo, hi = bbox()
    except (TypeError, ValueError, AttributeError):
        return origin
    lo = np.asarray(lo, dtype=np.float64).reshape(3)
    hi = np.asarray(hi, dtype=np.float64).reshape(3)
    local = 0.5 * (lo + hi)
    return T[:3, :3] @ local + T[:3, 3]


def _apply_radial_step(step: ExplodeStep, centres, offsets) -> None:
    _refuse_distance(float(step.distance_si))
    names = _unique_names(step.instances)
    if step.center is not None:
        center = np.asarray(step.center, dtype=np.float64)
    else:
        pts = [centres[name] for name in names]
        center = sum(pts) / float(len(pts))
    axis = None if step.axis is None else np.asarray(step.axis, dtype=np.float64)
    if axis is not None:
        axis_mag = float(np.linalg.norm(axis))
        if axis_mag < _ZERO:
            raise ExplodeError(
                ExplodeError.ZERO_DIRECTION,
                'Explode step has a zero-length direction.',
            )
        axis = axis / axis_mag
    for name in names:
        vec = centres[name] - center
        if axis is not None:
            vec = vec - float(np.dot(vec, axis)) * axis
        mag = float(np.linalg.norm(vec))
        if mag < _ZERO:
            raise ExplodeError(
                ExplodeError.ZERO_DIRECTION,
                'Explode step has a zero-length direction.',
            )
        offsets[name] = offsets[name] + (vec / mag) * float(step.distance_si)


def _origin_fingerprint(assembly) -> tuple:
    parts = []
    for inst in getattr(assembly, 'instances', ()) or ():
        t = np.asarray(getattr(inst, 'transform', np.eye(4)), dtype=float)
        parts.append((
            inst.name,
            float(t[0, 3]), float(t[1, 3]), float(t[2, 3]),
        ))
    return tuple(parts)


def _view_fingerprint(view) -> tuple:
    parts = []
    for step in getattr(view, 'steps', ()) or ():
        direction = getattr(step, 'direction', None)
        axis = getattr(step, 'axis', None)
        center = getattr(step, 'center', None)
        parts.append((
            tuple(getattr(step, 'instances', ()) or ()),
            float(getattr(step, 'distance_si', 0.0)),
            None if direction is None else tuple(float(x) for x in direction),
            bool(getattr(step, 'radial', False)),
            None if axis is None else tuple(float(x) for x in axis),
            None if center is None else tuple(float(x) for x in center),
            getattr(step, 'name', None),
        ))
    return tuple(parts)


def _explode_cache_key(assembly, view) -> tuple:
    return (
        id(view),
        int(getattr(assembly, '_solve_generation', 0)),
        _origin_fingerprint(assembly),
        _view_fingerprint(view),
    )


def _invalidate_explode_offset_cache(assembly) -> None:
    if assembly is None:
        return
    assembly._explode_offset_cache = None


def _cached_explode_offsets(assembly, view) -> dict[str, np.ndarray]:
    key = _explode_cache_key(assembly, view)
    cache = getattr(assembly, '_explode_offset_cache', None)
    if cache is not None and cache[0] == key:
        return cache[1]
    offsets = compute_explode_offsets(assembly, view)
    assembly._explode_offset_cache = (key, offsets)
    return offsets


def _committed_explode_offset_si(inst):
    """Overlay from the committed view only. Never reads the tween."""
    assembly = getattr(inst, '_assembly', None)
    if assembly is None:
        return None
    name = getattr(assembly, '_active_explode', None)
    if not name:
        return None
    views = getattr(assembly, '_explode_views', None) or {}
    view = views.get(name)
    if view is None:
        return None
    return _cached_explode_offsets(assembly, view).get(inst.name)


def _committed_transform(inst) -> np.ndarray:
    """Solved pose plus the committed explode overlay, if any."""
    T = instance_solved_transform(inst)
    offset = _committed_explode_offset_si(inst)
    if offset is None:
        return T
    T[:3, 3] = T[:3, 3] + np.asarray(offset, dtype=float)
    return T


def _drop_corrupt_tween(assembly, reason: str) -> None:
    """Paint-safe: drop a bad tween once, then fall through to committed."""
    key = (id(assembly), reason)
    if key not in _TWEEN_WARNED:
        _TWEEN_WARNED.add(key)
        _LOG.warning(
            'Explode tween dropped (%s); display uses the committed view.',
            reason,
        )
    assembly._explode_tween = None
    _bump_explode_display(assembly)


def _paint_tween(assembly, tween):
    """``(name, t)`` for paint, or ``(None, None)`` after dropping a bad tween."""
    try:
        name, t = tween
    except (TypeError, ValueError):
        _drop_corrupt_tween(assembly, 'corrupt')
        return None, None
    if not isinstance(name, str) or not name:
        _drop_corrupt_tween(assembly, 'name')
        return None, None
    try:
        t = float(t)
    except (TypeError, ValueError):
        _drop_corrupt_tween(assembly, 't')
        return None, None
    if not math.isfinite(t) or t < 0.0 or t > 1.0:
        _drop_corrupt_tween(assembly, 't')
        return None, None
    return name, t


def explode_offset_si(inst):
    """Live overlay for ``inst``, from the cached or current solved poses.

    A display tween ``(name, t)`` is read first and scaled here. It
    does not rewrite the committed full-offset cache. A corrupt ``t``
    is dropped (logged once) and the committed overlay is used.
    """
    assembly = getattr(inst, '_assembly', None)
    if assembly is None:
        return None
    tween = getattr(assembly, '_explode_tween', None)
    if tween is not None:
        name, t = _paint_tween(assembly, tween)
        if name is not None:
            views = getattr(assembly, '_explode_views', None) or {}
            view = views.get(name)
            if view is None:
                return None
            if t == 0.0:
                return None
            full = compute_explode_offsets(assembly, view)
            vec = full.get(inst.name)
            if vec is None:
                return None
            return np.asarray(vec, dtype=np.float64) * float(t)
    return _committed_explode_offset_si(inst)


def _warn_paint_once(inst, exc: ExplodeError) -> None:
    assembly = getattr(inst, '_assembly', None)
    key = (
        id(assembly),
        getattr(assembly, '_active_explode', None) if assembly is not None else None,
        getattr(exc, 'code', type(exc).__name__),
        getattr(inst, 'name', None),
    )
    if key in _PAINT_WARNED:
        return
    _PAINT_WARNED.add(key)
    message = (
        f'Explode overlay skipped on instance {getattr(inst, "name", "?")!r}: {exc}'
    )
    warnings.warn(message, UserWarning, stacklevel=3)
    notes = getattr(assembly, '_warnings', None) if assembly is not None else None
    if isinstance(notes, list):
        notes.append(message)


def apply_explode_translation(inst, transform):
    """Add the overlay translation to an already-chosen world 4×4.

    Paint and bounds catch a late ``ExplodeError`` (re-solve onto a
    centroid, or a removed instance) and keep the solved pose.
    """
    try:
        offset = explode_offset_si(inst)
    except ExplodeError as exc:
        _warn_paint_once(inst, exc)
        return transform
    if offset is None or transform is None:
        return transform
    T = np.array(transform, dtype=float, copy=True)
    T[:3, 3] = T[:3, 3] + np.asarray(offset, dtype=float)
    return T


def instance_solved_transform(inst) -> np.ndarray:
    """Mate-solved 4×4, no explode overlay."""
    T = getattr(inst, 'transform', None)
    if T is None:
        return np.eye(4, dtype=np.float64)
    return np.array(T, dtype=np.float64, copy=True)


def instance_display_transform(inst) -> np.ndarray:
    """Solved ``transform`` plus the explode overlay, if any."""
    return apply_explode_translation(inst, instance_solved_transform(inst))


def instance_export_transform(
    inst,
    *,
    exploded: bool = False,
    explode_view: Optional[str] = None,
) -> np.ndarray:
    """STEP placement: solved by default; exploded only when asked.

    ``explode_view`` names a view and refuses if it is missing.
    """
    if explode_view:
        assembly = getattr(inst, '_assembly', None)
        views = getattr(assembly, '_explode_views', None) or {}
        if explode_view not in views:
            raise ExplodeError(
                ExplodeError.UNKNOWN_VIEW,
                f'Explode view {explode_view!r} was not found.',
            )
        view = views[explode_view]
        T = instance_solved_transform(inst)
        offset = compute_explode_offsets(assembly, view).get(inst.name)
        if offset is None:
            return T
        T[:3, 3] = T[:3, 3] + np.asarray(offset, dtype=float)
        return T
    if exploded:
        return _committed_transform(inst)
    return instance_solved_transform(inst)


def instance_display_bbox(inst):
    """World AABB at the committed explode pose (not the tween).

    Bounds and interference read this. A mid-tween abort therefore
    cannot leave a stale overlay in those caches. A part-less
    instance, or one whose part has no ``bbox_si``, is the committed
    origin as a degenerate box.
    """
    T = _committed_transform(inst)
    part = getattr(inst, 'part', None)
    bbox = getattr(part, 'bbox_si', None) if part is not None else None
    if bbox is None:
        origin = tuple(float(v) for v in T[:3, 3])
        return origin, origin
    lo, hi = bbox()
    lo = np.asarray(lo, dtype=float).reshape(3)
    hi = np.asarray(hi, dtype=float).reshape(3)
    corners = [
        np.array([x, y, z], dtype=float)
        for x in (lo[0], hi[0])
        for y in (lo[1], hi[1])
        for z in (lo[2], hi[2])
    ]
    R = T[:3, :3]
    t = T[:3, 3]
    world = [R @ corner + t for corner in corners]
    stacked = np.stack(world, axis=0)
    return tuple(float(v) for v in stacked.min(axis=0)), tuple(
        float(v) for v in stacked.max(axis=0)
    )


def explode_state(assembly) -> dict:
    """Authored views plus the active name, for save/load."""
    views = getattr(assembly, '_explode_views', None) or {}
    return {
        'explode_views': [view.to_dict() for view in views.values()],
        'active_explode': getattr(assembly, '_active_explode', None),
    }


def _snapshot_explode_publication(assembly) -> dict:
    views = getattr(assembly, '_explode_views', None)
    return {
        'views': None if views is None else dict(views),
        'active': getattr(assembly, '_active_explode', None),
        'tween': getattr(assembly, '_explode_tween', None),
        'cache': getattr(assembly, '_explode_offset_cache', None),
    }


def _restore_explode_publication(assembly, snapshot: dict) -> None:
    """Put the previous registry and overlay back. Clocks stay monotonic."""
    views = snapshot.get('views')
    assembly._explode_views = {} if views is None else dict(views)
    assembly._active_explode = snapshot.get('active')
    assembly._explode_tween = snapshot.get('tween')
    assembly._explode_offset_cache = snapshot.get('cache')
    _bump_explode_clock(assembly)


def load_explode_state(assembly, payload: Mapping) -> None:
    """Replace authored views and re-apply the saved active name.

    Views are parsed into a temporary first. A bad payload leaves the
    current views in place.
    """
    parsed = [
        ExplodeView.from_dict(assembly, item)
        for item in payload.get('explode_views') or ()
    ]
    active = payload.get('active_explode')
    names = {view.name for view in parsed}
    if active and active not in names:
        raise ExplodeError(
            ExplodeError.UNKNOWN_VIEW,
            f'Explode view {active!r} was not found.',
        )
    new_views = {view.name: view for view in parsed}
    if active:
        # Unknown instance, zero direction, and empty radial are
        # apply-time refusals. Check the selected active view before
        # replacing the old registry or clearing the overlay. Inactive
        # stored views stay lazy and unapplied.
        compute_explode_offsets(assembly, new_views[active])
    previous = _snapshot_explode_publication(assembly)
    try:
        clear_explode(assembly)
        assembly._explode_views = new_views
        if active:
            apply_explode(assembly, active)
        assembly._explode_tween = None
    except Exception:
        _restore_explode_publication(assembly, previous)
        raise


def explode_state_hash(assembly) -> str:
    """Deterministic digest of authored explode views and the active name."""
    payload = explode_state(assembly)
    lines = [f'kenforma-explode-hash|v{_HASH_VERSION}']
    active = payload.get('active_explode') or ''
    lines.append(f'active|{active}')
    for view in payload.get('explode_views') or ():
        lines.append(f"view|{view['name']}")
        for index, step in enumerate(view.get('steps') or ()):
            lines.append('|'.join((
                'step',
                str(index),
                str(step.get('name') or ''),
                ','.join(step.get('instances') or ()),
                'radial' if step.get('radial') else 'dir',
                _fmt_vec(step.get('direction')),
                _fmt_num(step.get('distance_si')),
                _fmt_vec(step.get('axis')),
                _fmt_vec(step.get('center')),
            )))
    digest = hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()
    return f'sha256:{digest}'


def _fmt_num(value) -> str:
    if value is None:
        return ''
    return format(float(value), '.16g')


def _fmt_vec(value) -> str:
    if value is None:
        return ''
    vec = np.asarray(value, dtype=float).reshape(3)
    return ','.join(_fmt_num(component) for component in vec)


def auto_explode(
    assembly,
    name: str = 'auto',
    *,
    mode: str = 'radial',
    distance,
    axis=None,
) -> ExplodeView:
    """Convenience view: radial from the geometric-centre centroid, or radial about a mate axis.

    Each instance contributes its world bounding-box centre. Frame
    origins are used only when a part has no box.
    """
    names = [inst.name for inst in assembly.instances]
    if not names:
        raise ExplodeError(
            ExplodeError.EMPTY_INSTANCES,
            'Explode step names no instances.',
        )
    if mode == 'radial':
        view = explode_view(assembly, name)
        view.step(instances=names, radial=True, distance=distance, axis=axis)
        return view
    if mode == 'mate_axis':
        mate_axis = axis if axis is not None else _first_mate_axis(assembly)
        if mate_axis is None:
            raise ExplodeError(
                ExplodeError.NO_MATE_AXIS,
                'Auto-explode mode mate_axis found no aligned or concentric mate.',
            )
        view = explode_view(assembly, name)
        view.step(
            instances=names,
            radial=True,
            distance=distance,
            axis=mate_axis,
        )
        return view
    raise ExplodeError(
        ExplodeError.UNKNOWN_MODE,
        f'Auto-explode mode {mode!r} is not radial or mate_axis.',
    )


def _first_mate_axis(assembly) -> Optional[np.ndarray]:
    from kenforma.assembly import AxisRef, MateType

    axis_kinds = {MateType.ALIGNED, MateType.CONCENTRIC}
    for mate in getattr(assembly, 'mates', ()) or ():
        if getattr(mate, 'kind', None) not in axis_kinds:
            continue
        for entity in (getattr(mate, 'entity_a', None), getattr(mate, 'entity_b', None)):
            if not isinstance(entity, AxisRef):
                continue
            vec = _axis_direction_world(entity)
            if vec is not None:
                return vec
    return None


def _axis_direction_world(entity) -> Optional[np.ndarray]:
    """World unit direction of a mate axis, including a local-only fallback.

    ``direction_local`` is rotated by the owning instance's world
    rotation. Using the local vector as world is the B3 miss.
    """
    inst = getattr(entity, 'instance', None)
    if inst is None:
        return None
    T = np.asarray(getattr(inst, 'transform', None), dtype=float)
    if getattr(T, 'shape', None) != (4, 4):
        return None
    R = T[:3, :3]
    local = getattr(entity, 'direction_local', None)
    if local is not None:
        vec = R @ np.asarray(local, dtype=float).reshape(3)
    else:
        world = getattr(entity, 'direction_world', None)
        if world is None:
            return None
        vec = np.asarray(world, dtype=float).reshape(3)
    mag = float(np.linalg.norm(vec))
    if mag < _ZERO:
        return None
    return vec / mag
