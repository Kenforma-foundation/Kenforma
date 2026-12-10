"""
kenforma.part._derived_sketch
=============================
``Part.derived_sketch(src_sketch, on=plane_or_face)``.

Copies a 2-D sketch onto another plane or planar face. The derived
sketch is a live-linked profile: it stores ``derived_from`` (the
source name) and the same UV entities, placed by ``plane_obj``.
Every rebuild re-resolves ``derived_from`` and re-copies the source.
A rename of the source updates that reference. If the name no
longer resolves (deleted, or renamed without an update), authoring,
rebuild, and pickle load refuse with :class:`FeatureBuildError`
and do not build the old profile.

This module is authoring only and does not import OCC.
"""

from __future__ import annotations

import copy
from typing import Optional

from kenforma.part.feature_names import lookup_sketch
from kenforma.sketch import Sketch


#: Exact refusals. Tests assert ``str(exc) ==`` these strings.
NEEDS_SKETCH = (
    'Part.derived_sketch(src_sketch, ...) needs a Sketch, a sketch '
    'function, or a sketch name, got {got}.'
)
SKETCH_NOT_FOUND = (
    'Part.derived_sketch(src_sketch=...) did not find sketch {name!r}.'
)
CANNOT_DERIVE_3D = (
    'Part.derived_sketch cannot derive from a 3D sketch ({name!r}).'
)
NEEDS_ON = (
    'Part.derived_sketch(on=...) needs a reference plane or a planar '
    'face, got {got}.'
)
DUPLICATE_NAME = "Duplicate derived sketch name '{name}'."
SOURCE_GONE = (
    "Feature {name!r} (kind='derived_sketch') derived_from {source!r} "
    "does not resolve to a 2-D sketch."
)
SELF_CYCLE = (
    'Part.derived_sketch cannot derive {name!r} from itself.'
)
CHAIN_CYCLE = (
    'Part.derived_sketch cannot derive {name!r} from {source!r}: '
    'the derived_from chain cycles.'
)
CANNOT_DELETE_SOURCE = (
    "Cannot delete {name!r}: derived sketch {derived!r} is derived_from it."
)

PROFILE_SKETCH_KINDS = ('sketch', 'derived_sketch')

_SKETCH_COPY_ATTRS = (
    '_points', '_lines', '_arcs', '_circles', '_ellipses',
    '_polylines', '_constructions', '_curves', '_texts',
    '_entities', '_constraints', 'constraint_report',
    '_counters', '_blocks', '_block_instances', '_origin',
    '_replace_ops',
)


def _feature_build_error():
    from kenforma.export._step.errors import FeatureBuildError
    return FeatureBuildError


def _sketch3d_type():
    try:
        from kenforma.sketch3d import Sketch3D
    except ImportError:
        return None
    return Sketch3D


def _is_sketch3d(value) -> bool:
    cls = _sketch3d_type()
    return cls is not None and isinstance(value, cls)


def _registered_sketch(part, sketch) -> Optional[object]:
    """The profile feature that stores ``sketch`` by identity, or None."""
    if not isinstance(sketch, Sketch):
        return None
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) not in PROFILE_SKETCH_KINDS:
            continue
        if (feature.params or {}).get('sketch') is sketch:
            return feature
    return None


def resolve_source(part, src_sketch) -> Sketch:
    """The source :class:`Sketch`, or an exact refusal."""
    if _is_sketch3d(src_sketch):
        raise TypeError(CANNOT_DERIVE_3D.format(
            name=getattr(src_sketch, 'name', '') or type(src_sketch).__name__,
        ))
    if isinstance(src_sketch, Sketch):
        if _registered_sketch(part, src_sketch) is None:
            raise ValueError(SKETCH_NOT_FOUND.format(
                name=src_sketch.name or type(src_sketch).__name__,
            ))
        return src_sketch

    kind = getattr(src_sketch, 'kind', None)
    if kind is not None and hasattr(src_sketch, 'params'):
        name = getattr(src_sketch, 'name', '') or kind
        if kind == 'sketch_3d':
            raise TypeError(CANNOT_DERIVE_3D.format(name=name))
        if kind in PROFILE_SKETCH_KINDS:
            features = getattr(part, '_features', ()) or ()
            if not any(feature is src_sketch for feature in features):
                raise ValueError(SKETCH_NOT_FOUND.format(name=name))
            sketch = (src_sketch.params or {}).get('sketch')
            if isinstance(sketch, Sketch):
                return sketch
        raise TypeError(NEEDS_SKETCH.format(
            got=f'FeatureNode(kind={kind!r})',
        ))

    if isinstance(src_sketch, str):
        node = _feature_named(part, src_sketch)
        if node is None:
            raise ValueError(SKETCH_NOT_FOUND.format(name=src_sketch))
        if getattr(node, 'kind', None) == 'sketch_3d':
            raise TypeError(CANNOT_DERIVE_3D.format(name=src_sketch))
        sketch = (node.params or {}).get('sketch')
        if isinstance(sketch, Sketch):
            return sketch
        raise ValueError(SKETCH_NOT_FOUND.format(name=src_sketch))

    if callable(src_sketch):
        resolved = part._resolve_sketch(src_sketch)
        if isinstance(resolved, Sketch):
            if _registered_sketch(part, resolved) is None:
                raise ValueError(SKETCH_NOT_FOUND.format(
                    name=resolved.name or type(src_sketch).__name__,
                ))
            return resolved

    raise TypeError(NEEDS_SKETCH.format(got=type(src_sketch).__name__))


def _feature_named(part, name: str):
    node = lookup_sketch(part, name)
    if node is not None:
        return node
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'name', None) == name:
            return feature
    getter = getattr(part, '_feature_index', None)
    if getter is not None:
        found = getter.get(name)
        if found is not None:
            return found
    return None


def _profile_feature_named(part, name: str):
    """A 2-D profile feature named ``name``, or None."""
    if not isinstance(name, str) or not name:
        return None
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) not in PROFILE_SKETCH_KINDS:
            continue
        if getattr(feature, 'name', None) == name:
            return feature
    return None


def _validate_on(part, on) -> None:
    """Refuse a bad ``on=`` without naming or plane side effects."""
    from kenforma.part import ReferencePlane

    if isinstance(on, ReferencePlane):
        return
    if on is None:
        raise TypeError(NEEDS_ON.format(got='NoneType'))
    if hasattr(on, 'identifier'):
        part.named_face(on.identifier)
        return
    if isinstance(on, str):
        part.named_face(on)
        return
    raise TypeError(NEEDS_ON.format(got=type(on).__name__))


def resolve_on(part, on):
    """``(ReferencePlane, face_id_or_None)`` for ``on=``."""
    from kenforma.part import ReferencePlane

    if isinstance(on, ReferencePlane):
        face = getattr(on, 'source_face', None)
        return on, face if isinstance(face, str) and face else None
    if on is None:
        raise TypeError(NEEDS_ON.format(got='NoneType'))
    if hasattr(on, 'identifier'):
        identifier = on.identifier
        return part.plane_from_face(on), identifier
    if isinstance(on, str):
        return part.plane_from_face(on), on
    raise TypeError(NEEDS_ON.format(got=type(on).__name__))


def copy_onto(source: Sketch, plane, name: str) -> Sketch:
    """Deep copy of ``source`` rebound to ``plane`` under ``name``."""
    copied = copy.deepcopy(source)
    copied._name = name
    copied._plane = plane.plane
    return copied


def recopy_into(dest: Sketch, source: Sketch, plane=None) -> Sketch:
    """Replace ``dest`` entities with a copy of ``source``; keep name/plane."""
    fresh = copy.deepcopy(source)
    for attr in _SKETCH_COPY_ATTRS:
        if hasattr(fresh, attr):
            setattr(dest, attr, getattr(fresh, attr))
    if plane is not None:
        dest._plane = plane.plane
    return dest


def _assert_no_cycle(part, derived_name: str, source_name: str) -> None:
    error = _feature_build_error()
    if source_name == derived_name:
        raise error(SELF_CYCLE.format(name=derived_name))
    seen = {derived_name}
    current = source_name
    while current:
        if current in seen:
            raise error(CHAIN_CYCLE.format(
                name=derived_name, source=source_name,
            ))
        seen.add(current)
        node = _profile_feature_named(part, current)
        if node is None or getattr(node, 'kind', None) != 'derived_sketch':
            return
        current = (node.params or {}).get('derived_from')


def _source_sketch_or_error(part, node, source_name: str) -> Sketch:
    error = _feature_build_error()
    gone = error(SOURCE_GONE.format(name=node.name, source=source_name))
    source_node = _profile_feature_named(part, source_name)
    if source_node is None:
        named = _feature_named(part, source_name)
        if named is not None and getattr(named, 'kind', None) == 'sketch_3d':
            raise gone
        raise gone
    _assert_no_cycle(part, node.name, source_name)
    sketch = (source_node.params or {}).get('sketch')
    if not isinstance(sketch, Sketch):
        raise gone
    return sketch


def refresh_derived_sketch(part, node) -> Sketch:
    """Re-copy ``node`` from the live ``derived_from`` source."""
    source_name = (node.params or {}).get('derived_from')
    source = _source_sketch_or_error(part, node, source_name)
    plane = (node.params or {}).get('plane_obj')
    dest = (node.params or {}).get('sketch')
    if isinstance(dest, Sketch):
        return recopy_into(dest, source, plane)
    copied = copy_onto(source, plane, node.name)
    node.params['sketch'] = copied
    return copied


def sync_derived_sketches(part, *, fail_closed: bool = False):
    """Re-copy every derived sketch from its resolved source.

    Tree order so a derived-of-derived sees an already-refreshed
    parent. A missing, non-2-D, or cyclic ``derived_from`` raises
    :class:`FeatureBuildError` and leaves later nodes untouched.

    ``fail_closed=True`` is the viewport path: each refusal is
    recorded, later nodes still run, and dependents of a failed
    source are refused rather than rebuilt from a stale copy.
    Evaluate keeps the default (raise).
    """
    error = _feature_build_error()
    failures = []
    failed_names = set()
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) != 'derived_sketch':
            continue
        source_name = (feature.params or {}).get('derived_from')
        if fail_closed and source_name in failed_names:
            failures.append((
                feature,
                error(SOURCE_GONE.format(
                    name=feature.name, source=source_name,
                )),
            ))
            failed_names.add(feature.name)
            continue
        try:
            refresh_derived_sketch(part, feature)
        except error as exc:
            if not fail_closed:
                raise
            failures.append((feature, exc))
            failed_names.add(feature.name)
    return failures


def validate_derived_from(part) -> None:
    """Refuse if any ``derived_from`` does not resolve to a 2-D sketch."""
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) != 'derived_sketch':
            continue
        source_name = (feature.params or {}).get('derived_from')
        _source_sketch_or_error(part, feature, source_name)


def retarget_derived_from(part, old_name: str, new_name: str) -> None:
    """Point every ``derived_from == old_name`` at ``new_name``."""
    if not old_name or old_name == new_name:
        return
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) != 'derived_sketch':
            continue
        params = feature.params or {}
        if params.get('derived_from') == old_name:
            params['derived_from'] = new_name


def dependents_of(part, source_name: str) -> list:
    """Derived-sketch features whose ``derived_from`` is ``source_name``."""
    if not source_name:
        return []
    return [
        feature for feature in getattr(part, '_features', ()) or ()
        if getattr(feature, 'kind', None) == 'derived_sketch'
        and (feature.params or {}).get('derived_from') == source_name
    ]


def refuse_delete_source(part, node) -> None:
    """Refuse deleting a sketch that a derived sketch still links to."""
    name = getattr(node, 'name', None)
    deps = dependents_of(part, name)
    if not deps:
        return
    raise _feature_build_error()(CANNOT_DELETE_SOURCE.format(
        name=name, derived=deps[0].name,
    ))


def derived_sketch(part, src_sketch, on, *, name: Optional[str] = None):
    """Register a derived sketch on ``part`` and return the copied Sketch."""
    from kenforma.part import FeatureNode

    source = resolve_source(part, src_sketch)
    _validate_on(part, on)
    feature_name = name or part._next_auto_name('DerivedSketch')
    existing = next(
        (feature for feature in part._features
         if getattr(feature, 'kind', None) in PROFILE_SKETCH_KINDS
         and feature.name == feature_name),
        None,
    )
    if existing is not None:
        raise ValueError(DUPLICATE_NAME.format(name=feature_name))
    _assert_no_cycle(part, feature_name, source.name)
    if name is None:
        feature_name = part._auto_name('DerivedSketch')

    plane, on_face = resolve_on(part, on)
    copied = copy_onto(source, plane, feature_name)
    params = {
        'derived_from': source.name,
        'plane': plane.name,
        'plane_offset': getattr(plane, 'offset', 0.0),
        'plane_obj': plane,
        'sketch': copied,
    }
    if on_face:
        params['on'] = on_face
    node = FeatureNode(
        name=feature_name,
        kind='derived_sketch',
        params=params,
        source_kind=getattr(plane, 'source_kind', None),
        source_instance=getattr(plane, 'source_instance', None),
        source_id=getattr(plane, 'source_id', None),
        source_handle_kind=getattr(plane, 'source_handle_kind', None),
    )
    face = getattr(plane, 'source_face', None)
    if isinstance(face, str) and face:
        node.plane_source_face = face
    node.method = 'derived_sketch'
    part._register_feature(node)
    return copied
