"""External references: in-context links to another component's geometry."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

import numpy as np

from kenforma.geometry.registry import FaceNotActiveError


STATUS_IN_CONTEXT = 'in_context'
STATUS_LOCKED = 'locked'
STATUS_BROKEN = 'broken'
STATUSES = frozenset({STATUS_IN_CONTEXT, STATUS_LOCKED, STATUS_BROKEN})
KIND_FACE, KIND_EDGE, KIND_VERTEX = 'face', 'edge', 'vertex'
KINDS = frozenset({KIND_FACE, KIND_EDGE, KIND_VERTEX})
ASSEMBLY_READER_VERSION = 1
ASSEMBLY_READER_EXTERNAL = 1
CODE_UNKNOWN_COMPONENT = 'unknown_component'
CODE_UNKNOWN_ENTITY = 'unknown_entity'
CODE_INVALID_ASSEMBLY = 'invalid_assembly'
CODE_INVALID_COMPONENT = 'invalid_component'
CODE_INVALID_ENTITY = 'invalid_entity'
CODE_SELF_REFERENCE = 'self_reference'
CODE_NESTED_INSTANCE = 'nested_instance'
CODE_MALFORMED = 'malformed'
CODE_MIN_READER = 'min_reader'
ERROR_MISSING_SKETCH = 'missing_sketch'
ERROR_MISSING_OWNER = 'missing_owner'
ERROR_BAD_TRANSFORM = 'bad_transform'
_EDGE_RE = re.compile(r'^(?P<face>.+)\.edge_(?P<n>\d+)$')
_VERTEX_ON_EDGE_RE = re.compile(
    r'^(?P<edge>.+\.edge_\d+)\.(?P<end>start|end)$')
_VERTEX_ON_FACE_RE = re.compile(r'^(?P<face>.+)\.vertex_(?P<n>\d+)$')
_MM_TO_M = 1e-3
# 1 µm in SI. Local geometry that drifts past this is a different entity.
_GEOM_ATOL = 1e-6
_LOOKUP = (ValueError, KeyError, IndexError, TypeError, AttributeError,
           RuntimeError, FaceNotActiveError)


class ExternalReferenceError(ValueError):
    """An external reference could not be created, loaded, or applied."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def _need(ok, message, code) -> None:
    if not ok:
        raise ExternalReferenceError(message, code)


@dataclass
class ExternalReference:
    """Stable link to geometry on another assembly component."""

    component_instance_id: str
    persistent_entity_id: str
    entity_kind: str
    capture_transform: list
    last_geometry: dict = field(default_factory=dict)
    status: str = STATUS_IN_CONTEXT
    owner_kind: str = 'sketch'
    owner_name: str = ''
    owner_instance_id: str | None = None
    ref_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def in_context(self) -> bool:
        return self.status == STATUS_IN_CONTEXT

    @property
    def locked(self) -> bool:
        return self.status == STATUS_LOCKED

    @property
    def broken(self) -> bool:
        return self.status == STATUS_BROKEN

    def lock(self) -> None:
        self.status = STATUS_LOCKED

    def unlock(self) -> None:
        if self.status != STATUS_BROKEN:
            self.status = STATUS_IN_CONTEXT

    def to_dict(self) -> dict:
        dumped = {
            'ref_id': self.ref_id,
            'component_instance_id': self.component_instance_id,
            'persistent_entity_id': self.persistent_entity_id,
            'entity_kind': self.entity_kind,
            'capture_transform': _matrix_list(self.capture_transform),
            'last_geometry': dict(self.last_geometry or {}),
            'status': self.status,
            'owner_kind': self.owner_kind,
            'owner_name': self.owner_name,
        }
        if self.owner_instance_id is not None:
            dumped['owner_instance_id'] = self.owner_instance_id
        return dumped


def convert_external(sketch, assembly, component, entity) -> ExternalReference:
    ref = _build_external_reference(sketch, assembly, component, entity)
    part = getattr(sketch, 'owning_part', None)
    existing = _existing_convert(
        sketch, part, ref.component_instance_id, ref.persistent_entity_id)
    if existing is not None:
        return existing
    _append_ref(sketch, ref)
    if part is not None:
        _append_ref(part, ref)
    return ref


def rebuild_external_references(assembly) -> None:
    seen: set[int] = set()
    for inst in _instances_of(assembly):
        part = getattr(inst, 'part', None)
        if part is None:
            continue
        for ref in list(getattr(part, '_external_references', ()) or ()):
            _rebuild_seen(assembly, ref, seen)
        for node in getattr(part, '_features', ()) or ():
            if getattr(node, 'kind', None) != 'sketch':
                continue
            sketch = (getattr(node, 'params', None) or {}).get('sketch')
            for ref in list(getattr(sketch, '_external_references', ()) or ()):
                _rebuild_seen(assembly, ref, seen)
    for ref in list(getattr(assembly, '_external_references', ()) or ()):
        _rebuild_seen(assembly, ref, seen)


def dump_part_external_references(part) -> list:
    return [ref.to_dict() for ref in getattr(part, '_external_references', ()) or ()]


def dump_sketch_external_references(sketch) -> list:
    return dump_part_external_references(sketch)


def dump_assembly_external_references(assembly) -> list:
    rows, seen = [], set()
    for inst in _instances_of(assembly):
        part = getattr(inst, 'part', None)
        if part is None:
            continue
        for ref in getattr(part, '_external_references', ()) or ():
            if id(ref) in seen:
                continue
            seen.add(id(ref))
            row = ref.to_dict()
            row['owner_instance'] = _instance_key(inst)
            row['owner_instance_id'] = _instance_key(inst)
            rows.append(row)
    for ref in getattr(assembly, '_external_references', ()) or ():
        if id(ref) in seen:
            continue
        seen.add(id(ref))
        rows.append(ref.to_dict())
    return rows


def dump_assembly_min_reader(assembly) -> int | None:
    return ASSEMBLY_READER_EXTERNAL if dump_assembly_external_references(
        assembly) else None


def require_assembly_min_reader(payload) -> None:
    if not isinstance(payload, dict) or payload.get('min_reader') is None:
        return
    raw = payload.get('min_reader')
    try:
        needed = int(raw)
    except (TypeError, ValueError) as exc:
        raise ExternalReferenceError(
            f'min_reader {raw!r} is not an integer.',
            code=CODE_MIN_READER) from exc
    _need(needed <= ASSEMBLY_READER_VERSION,
          f'this reader is version {ASSEMBLY_READER_VERSION}; '
          f'the file requires min_reader {needed}.', CODE_MIN_READER)


def load_part_external_references(part, payload) -> None:
    if not isinstance(payload, dict) or 'external_references' not in payload:
        return
    incoming = _parse_ref_rows(payload.get('external_references'))
    for ref in incoming:
        _append_ref(part, ref)


def load_sketch_external_references(sketch, payload) -> None:
    load_part_external_references(sketch, payload)


def load_assembly_external_references(assembly, payload) -> None:
    require_assembly_min_reader(payload)
    if not isinstance(payload, dict) or 'external_references' not in payload:
        return
    planned = _parse_assembly_ref_rows(payload.get('external_references'))
    prepared = []
    for owner_id, ref in planned:
        _need(isinstance(owner_id, str) and owner_id,
              'external reference is missing owner_instance.',
              CODE_MALFORMED)
        inst = _find_instance(assembly, owner_id)
        _need(inst is not None and getattr(inst, 'part', None) is not None,
              f'owner instance {owner_id!r} is not in this assembly.',
              CODE_UNKNOWN_COMPONENT)
        attach_sketch = False
        if getattr(ref, 'owner_kind', None) == 'sketch' and getattr(
                ref, 'owner_name', None):
            sketch = _named_sketch(inst.part, ref.owner_name)
            if sketch is None:
                _mark_owner_or_sketch_broken(
                    ref,
                    f'sketch {ref.owner_name!r} was not found on '
                    f'{inst.name!r}.',
                    ERROR_MISSING_SKETCH)
            else:
                attach_sketch = True
        prepared.append((inst, ref, attach_sketch))
    for inst, ref, attach_sketch in prepared:
        _append_ref(inst.part, ref)
        if attach_sketch:
            _attach_to_named_sketch(inst.part, ref)


def _parse_ref_rows(rows) -> list:
    _need(isinstance(rows, list), 'external_references must be a list.',
          CODE_MALFORMED)
    return [_ref_from_dict(row) for row in rows]


def _parse_assembly_ref_rows(rows) -> list:
    _need(isinstance(rows, list), 'external_references must be a list.',
          CODE_MALFORMED)
    planned = []
    for row in rows:
        _need(isinstance(row, dict),
              'external_references row must be an object.', CODE_MALFORMED)
        owner = row.get('owner_instance_id') or row.get('owner_instance')
        planned.append((owner, _ref_from_dict(row)))
    return planned


def _ref_from_dict(row) -> ExternalReference:
    _need(isinstance(row, dict),
          'external_references row must be an object.', CODE_MALFORMED)
    component, entity_id = row.get('component_instance_id'), row.get(
        'persistent_entity_id')
    kind = row.get('entity_kind')
    _need(isinstance(component, str) and component,
          'external reference is missing component_instance_id.',
          CODE_MALFORMED)
    _need(isinstance(entity_id, str) and entity_id,
          'external reference is missing persistent_entity_id.',
          CODE_MALFORMED)
    _need(kind in KINDS,
          f'external reference entity_kind {kind!r} is not supported.',
          CODE_MALFORMED)
    status = row.get('status', STATUS_IN_CONTEXT)
    _need(status in STATUSES,
          f'external reference status {status!r} is not supported.',
          CODE_MALFORMED)
    last = row.get('last_geometry')
    if last is None:
        last = {'kind': kind, 'identifier': entity_id}
    _need(isinstance(last, dict),
          'external reference last_geometry must be an object.',
          CODE_MALFORMED)
    ref_id = row.get('ref_id')
    _need(ref_id is None or isinstance(ref_id, str),
          'external reference ref_id must be a string.', CODE_MALFORMED)
    return ExternalReference(
        component_instance_id=component,
        persistent_entity_id=entity_id,
        entity_kind=kind,
        capture_transform=_matrix_list(row.get('capture_transform')),
        last_geometry=dict(last),
        status=status,
        owner_kind=str(row.get('owner_kind') or 'sketch'),
        owner_name=str(row.get('owner_name') or ''),
        owner_instance_id=(
            str(row['owner_instance_id'])
            if row.get('owner_instance_id') else None),
        ref_id=ref_id or uuid.uuid4().hex,
    )


def _build_external_reference(sketch, assembly, component, entity):
    _need(assembly is not None and hasattr(assembly, '_instances'),
          'convert_external requires an Assembly.', CODE_INVALID_ASSEMBLY)
    inst = _resolve_component(assembly, component)
    kind, entity_id = _classify_entity(entity)
    _need(_entity_verified(inst, kind, entity_id),
          f'entity {entity_id!r} was not found on {inst.name!r}.',
          CODE_UNKNOWN_ENTITY)
    owner_part = getattr(sketch, 'owning_part', None)
    owner_inst = _owner_instance(assembly, owner_part)
    _need(not (owner_part is not None and inst.part is owner_part),
          'convert_external cannot reference the owning part.',
          CODE_SELF_REFERENCE)
    _need(not (owner_inst is not None
               and _instance_key(owner_inst) == _instance_key(inst)),
          'convert_external cannot reference the owning instance.',
          CODE_SELF_REFERENCE)
    owner_id = _instance_key(owner_inst) if owner_inst is not None else None
    captured = _capture_geometry(
        inst, kind, entity_id, owner=owner_inst)
    status = (
        STATUS_BROKEN if captured.get('error_code') == ERROR_BAD_TRANSFORM
        else STATUS_IN_CONTEXT)
    return ExternalReference(
        component_instance_id=_instance_key(inst),
        persistent_entity_id=entity_id,
        entity_kind=kind,
        capture_transform=_matrix_list(getattr(inst, 'transform', None)),
        last_geometry=captured,
        status=status,
        owner_kind='sketch',
        owner_name=str(getattr(sketch, '_name', '') or ''),
        owner_instance_id=owner_id,
    )


def _rebuild_seen(assembly, ref, seen: set[int]) -> None:
    ident = id(ref)
    if ident in seen:
        return
    seen.add(ident)
    if getattr(ref, 'status', None) == STATUS_LOCKED:
        return
    if _sticky_owner_or_sketch(ref):
        return
    target = _find_instance(assembly, ref.component_instance_id)
    owner = None
    if getattr(ref, 'owner_instance_id', None):
        owner = _find_instance(assembly, ref.owner_instance_id)
        if owner is None:
            _mark_owner_or_sketch_broken(
                ref,
                f'owner instance {ref.owner_instance_id!r} is not in '
                f'this assembly.',
                ERROR_MISSING_OWNER)
            return
        if _keep_broken_missing_sketch(owner, ref):
            return
    if (target is None or getattr(target, 'part', None) is None
            or not _entity_verified(
                target, ref.entity_kind, ref.persistent_entity_id)):
        ref.status = STATUS_BROKEN
        return
    captured = _capture_geometry(
        target, ref.entity_kind, ref.persistent_entity_id, owner=owner)
    if (captured.get('error_code') == ERROR_BAD_TRANSFORM
            or not (captured.get('local') or captured.get('world'))):
        ref.status = STATUS_BROKEN
        return
    if not _geometry_matches(ref.last_geometry, captured):
        ref.status = STATUS_BROKEN
        return
    ref.last_geometry = captured
    ref.capture_transform = _matrix_list(target.transform)
    ref.status = STATUS_IN_CONTEXT


def _resolve_component(assembly, component):
    _need(component is not None,
          'convert_external requires a component instance.',
          CODE_INVALID_COMPONENT)
    if _is_nested_component(component):
        raise ExternalReferenceError(
            'convert_external cannot reference a nested subassembly '
            'component.', CODE_NESTED_INSTANCE)
    if isinstance(component, str):
        name = component
        found = _find_instance_by_name(assembly, name)
        if found is None:
            leaf = _find_leaf_by_name(assembly, name)
            if leaf is not None:
                raise ExternalReferenceError(
                    f'component {name!r} is inside a subassembly.',
                    CODE_NESTED_INSTANCE)
            _need(False, f'component {name!r} is not in this assembly.',
                  CODE_UNKNOWN_COMPONENT)
        if _is_nested_component(found):
            raise ExternalReferenceError(
                'convert_external cannot reference a nested subassembly '
                'component.', CODE_NESTED_INSTANCE)
        return found
    name = getattr(component, 'name', None)
    _need(isinstance(name, str) and hasattr(component, 'transform'),
          'convert_external component must be a PartInstance or name.',
          CODE_INVALID_COMPONENT)
    for inst in _instances_of(assembly):
        if inst is component:
            if _is_nested_component(inst):
                raise ExternalReferenceError(
                    'convert_external cannot reference a nested '
                    'subassembly component.', CODE_NESTED_INSTANCE)
            return inst
    found = _find_instance(assembly, getattr(component, 'instance_id', None))
    if found is not None:
        if _is_nested_component(found):
            raise ExternalReferenceError(
                'convert_external cannot reference a nested subassembly '
                'component.', CODE_NESTED_INSTANCE)
        return found
    _need(False, f'component {name!r} is not in this assembly.',
          CODE_UNKNOWN_COMPONENT)


def _classify_entity(entity) -> tuple[str, str]:
    identifier = getattr(entity, 'identifier', None)
    if identifier is None:
        identifier = getattr(entity, 'name', None)
    if identifier is None:
        identifier = entity
    _need(isinstance(identifier, str) and identifier,
          'convert_external entity must be a face, edge, or vertex id.',
          CODE_INVALID_ENTITY)
    cls_name = type(entity).__name__
    if cls_name == 'NamedEdge':
        return KIND_EDGE, identifier
    if cls_name == 'NamedFace':
        return KIND_FACE, identifier
    if _VERTEX_ON_FACE_RE.match(identifier):
        raise ExternalReferenceError(
            f'entity {identifier!r} is a face vertex id; use an edge '
            f'start or end (e.g. Face.edge_0.start).', CODE_INVALID_ENTITY)
    if _VERTEX_ON_EDGE_RE.match(identifier):
        return KIND_VERTEX, identifier
    if _EDGE_RE.match(identifier):
        return KIND_EDGE, identifier
    return KIND_FACE, identifier


def _entity_verified(instance, kind: str, entity_id: str) -> bool:
    part = getattr(instance, 'part', None)
    if part is None:
        return False
    if kind == KIND_FACE:
        return _face_exists(part, entity_id)
    if kind == KIND_EDGE:
        return _edge_lookup(part, entity_id)
    if kind == KIND_VERTEX:
        on_edge = _VERTEX_ON_EDGE_RE.match(entity_id)
        return bool(on_edge and _edge_lookup(part, on_edge.group('edge'))
                    and _local_vertex(part, entity_id))
    return False


def _entity_exists(instance, kind: str, entity_id: str) -> bool:
    return _entity_verified(instance, kind, entity_id)


def _face_exists(part, entity_id: str) -> bool:
    has = getattr(part, 'has_named_face', None)
    if not callable(has) or not has(entity_id):
        return False
    try:
        part.named_face(entity_id)
    except _LOOKUP:
        return False
    return True


def _edge_lookup(part, entity_id: str) -> bool:
    match = _EDGE_RE.match(entity_id)
    if match is None or not _face_exists(part, match.group('face')):
        return False
    named_edge = getattr(part, 'named_edge', None)
    if not callable(named_edge):
        return False
    try:
        named_edge(entity_id)
    except _LOOKUP:
        return False
    return True


def _capture_geometry(instance, kind: str, entity_id: str, owner=None) -> dict:
    local = _local_geometry(instance, kind, entity_id)
    dumped = {'kind': kind, 'identifier': entity_id}
    if not local:
        return dumped
    dumped['local'] = local
    T_target = _as_matrix(getattr(instance, 'transform', None))
    if T_target is None or not _invertible(T_target):
        dumped['error'] = 'instance transform is not a usable 4x4 matrix.'
        dumped['error_code'] = ERROR_BAD_TRANSFORM
        return dumped
    if owner is not None:
        T_owner = _as_matrix(getattr(owner, 'transform', None))
        if T_owner is None or not _invertible(T_owner):
            dumped['error'] = 'owner transform is not a usable 4x4 matrix.'
            dumped['error_code'] = ERROR_BAD_TRANSFORM
            return dumped
        T_rel = np.linalg.inv(T_owner) @ T_target
        owner_geom = _apply_transform(T_rel, local)
        if owner_geom:
            dumped['owner'] = owner_geom
            world = _apply_transform(T_owner, owner_geom)
        else:
            world = _apply_transform(T_target, local)
    else:
        world = _apply_transform(T_target, local)
    if world:
        dumped['world'] = world
    return dumped


def _local_geometry(instance, kind: str, entity_id: str) -> dict:
    part = getattr(instance, 'part', None)
    if part is None:
        return {}
    if kind == KIND_FACE:
        return _local_face(part, entity_id)
    if kind == KIND_EDGE:
        return _local_edge(part, entity_id)
    if kind == KIND_VERTEX:
        return _local_vertex(part, entity_id)
    return {}


def _local_face(part, entity_id: str) -> dict:
    from kenforma.geometry.face_frame import named_face_frame
    try:
        frame = named_face_frame(part, entity_id)
    except FaceNotActiveError:
        return {}
    if frame is None:
        return {}
    # FaceFrame is SI metres, matching PartInstance.transform.
    local = {'point': [float(v) for v in frame.point]}
    if frame.normal is not None:
        local['normal'] = [float(v) for v in frame.normal]
    if frame.axis is not None:
        local['axis'] = [float(v) for v in frame.axis]
    if frame.radius is not None:
        local['radius'] = float(frame.radius)
    return local


def _local_edge(part, entity_id: str) -> dict:
    named_edge = getattr(part, 'named_edge', None)
    if not callable(named_edge):
        return {}
    try:
        edge = named_edge(entity_id)
    except _LOOKUP:
        return {}
    local = {}
    start, end = _point_si(getattr(edge, 'start', None)), _point_si(
        getattr(edge, 'end', None))
    if start is not None:
        local['start'] = start
    if end is not None:
        local['end'] = end
    return local


def _local_vertex(part, entity_id: str) -> dict:
    on_edge = _VERTEX_ON_EDGE_RE.match(entity_id)
    if on_edge is None:
        return {}
    point = _local_edge(part, on_edge.group('edge')).get(on_edge.group('end'))
    return {'point': list(point)} if point is not None else {}


def _point_si(value):
    """NamedEdge start/end are millimetres; convert to SI metres."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    if not hasattr(value, '__iter__'):
        return None
    coords = [float(v) for v in value]
    return [c * _MM_TO_M for c in coords] if len(coords) == 3 else None


def _apply_transform(transform, local: dict) -> dict:
    if not local:
        return {}
    T = _as_matrix(transform)
    if T is None:
        return {}
    R, world = T[:3, :3], {}
    for key in ('point', 'start', 'end'):
        if local.get(key) is None:
            continue
        p = np.asarray(local[key], dtype=float)
        world[key] = (T @ np.array((p[0], p[1], p[2], 1.0)))[:3].tolist()
    for key in ('normal', 'axis'):
        if local.get(key) is None:
            continue
        world[key] = (R @ np.asarray(local[key], dtype=float)).tolist()
    if 'radius' in local:
        world['radius'] = local['radius']
    return world


def _as_matrix(transform):
    if transform is None:
        return np.eye(4)
    try:
        T = np.asarray(transform, dtype=float)
    except (TypeError, ValueError):
        return None
    if T.shape != (4, 4) or not np.isfinite(T).all():
        return None
    return T


def _invertible(transform) -> bool:
    try:
        if abs(float(np.linalg.det(transform))) < 1e-12:
            return False
        inverse = np.linalg.inv(transform)
    except np.linalg.LinAlgError:
        return False
    return bool(np.isfinite(inverse).all())


def _matrix_list(transform) -> list:
    T = np.asarray(
        transform if transform is not None else np.eye(4), dtype=float)
    _need(T.shape == (4, 4), 'capture_transform must be a 4x4 matrix.',
          CODE_MALFORMED)
    return [[float(v) for v in row] for row in T.tolist()]


def _geometry_matches(previous, captured) -> bool:
    prev_local = (previous or {}).get('local') or {}
    new_local = (captured or {}).get('local') or {}
    if not prev_local:
        return True
    if not new_local:
        return False
    for key in ('point', 'start', 'end', 'normal', 'axis'):
        a, b = prev_local.get(key), new_local.get(key)
        if a is None and b is None:
            continue
        if a is None or b is None:
            return False
        if float(np.linalg.norm(
                np.asarray(a, dtype=float) - np.asarray(b, dtype=float))
                 ) > _GEOM_ATOL:
            return False
    if 'radius' in prev_local or 'radius' in new_local:
        try:
            ra = float(prev_local.get('radius', 0.0))
            rb = float(new_local.get('radius', 0.0))
        except (TypeError, ValueError):
            return False
        if abs(ra - rb) > _GEOM_ATOL:
            return False
    return True


def _instances_of(assembly):
    return list(getattr(assembly, '_instances', ()) or ())


def _instance_key(inst) -> str:
    ident = getattr(inst, 'instance_id', None)
    if isinstance(ident, str) and ident:
        return ident
    ident = uuid.uuid4().hex
    inst.instance_id = ident
    return ident


def _sticky_owner_or_sketch(ref) -> bool:
    if getattr(ref, 'status', None) != STATUS_BROKEN:
        return False
    last = ref.last_geometry or {}
    code = last.get('error_code')
    if code in (ERROR_MISSING_SKETCH, ERROR_MISSING_OWNER):
        return True
    err = last.get('error')
    return isinstance(err, str) and (
        'was not found on' in err or 'is not in this assembly' in err)


def _owner_sketch_missing(owner, ref) -> bool:
    if getattr(ref, 'owner_kind', None) != 'sketch':
        return False
    name = getattr(ref, 'owner_name', None)
    if not name or getattr(owner, 'part', None) is None:
        return False
    return _named_sketch(owner.part, name) is None


def _keep_broken_missing_sketch(owner, ref) -> bool:
    if getattr(ref, 'status', None) != STATUS_BROKEN:
        return False
    if not _owner_sketch_missing(owner, ref):
        return False
    last = ref.last_geometry or {}
    if last.get('error_code') == ERROR_MISSING_SKETCH:
        return True
    err = last.get('error')
    return isinstance(err, str) and 'was not found on' in err


def _mark_owner_or_sketch_broken(ref, message, code) -> None:
    ref.status = STATUS_BROKEN
    last = dict(ref.last_geometry or {})
    last['error'] = message
    last['error_code'] = code
    ref.last_geometry = last


def _find_instance(assembly, ident):
    if not ident:
        return None
    for inst in _instances_of(assembly):
        if _instance_key(inst) == ident:
            return inst
    return None


def _find_instance_by_name(assembly, name):
    if not name:
        return None
    for inst in _instances_of(assembly):
        if inst.name == name:
            return inst
    return None


def _iter_leaf_instances(assembly):
    for inst in _instances_of(assembly):
        yield inst
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        child = getattr(sub, 'assembly', None)
        if child is not None:
            yield from _iter_leaf_instances(child)


def _find_leaf_by_name(assembly, name):
    if not name:
        return None
    for inst in _iter_leaf_instances(assembly):
        if inst.name == name:
            return inst
        if getattr(inst, '_subassembly_local_name', None) == name:
            return inst
    return None


def _is_nested_component(component) -> bool:
    if component is None or isinstance(component, str):
        return False
    if type(component).__name__ == 'SubassemblyInstance':
        return True
    return getattr(component, '_subassembly', None) is not None


def _owner_instance(assembly, part):
    if part is None:
        return None
    for inst in _instances_of(assembly):
        if inst.part is part:
            return inst
    return None


def _ref_store(owner) -> list:
    store = getattr(owner, '_external_references', None)
    if store is None:
        store = []
        owner._external_references = store
    return store


def _append_ref(owner, ref) -> None:
    store = _ref_store(owner)
    if any(existing.ref_id == ref.ref_id for existing in store):
        return
    store.append(ref)


def _existing_convert(sketch, part, inst_id, entity_id):
    for owner in (sketch, part):
        if owner is None:
            continue
        for ref in getattr(owner, '_external_references', ()) or ():
            if (ref.component_instance_id == inst_id
                    and ref.persistent_entity_id == entity_id):
                return ref
    return None


def _named_sketch(part, name):
    if not name:
        return None
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'kind', None) != 'sketch':
            continue
        if getattr(node, 'name', None) != name:
            continue
        return (getattr(node, 'params', None) or {}).get('sketch')
    return None


def _attach_to_named_sketch(part, ref) -> None:
    if getattr(ref, 'owner_kind', None) != 'sketch' or not getattr(
            ref, 'owner_name', None):
        return
    sketch = _named_sketch(part, ref.owner_name)
    _need(sketch is not None,
          f'sketch {ref.owner_name!r} was not found.',
          CODE_UNKNOWN_ENTITY)
    _append_ref(sketch, ref)
