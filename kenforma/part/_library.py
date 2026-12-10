"""Insert a saved feature set onto a planar face.

``Part.insert_library_feature(path, at=face)`` loads a ``.kenforma``
fragment, remaps its sketches onto ``face``, and registers the
features on this part. Placement requires a planar face.

Save format records the insert (path, face, names). Old dumps omit
``library_features``. A reader that sees ``version`` greater than
:data:`LIBRARY_FEATURE_FORMAT` refuses. Missing ``version`` is
format 0.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path

from kenforma.part._freeze import _unwrap_table, in_source_run_safe


LIBRARY_FEATURE_FORMAT = 1
LIBRARY_FEATURE_TABLE_BAD_VERSION = (
    'Library-feature table version {got!r} is not supported '
    f'(expected {LIBRARY_FEATURE_FORMAT}).'
)
LIBRARY_MISSING = 'Library feature file {path!r} was not found.'
LIBRARY_INVALID = (
    'Library feature file {path!r} is not a valid .kenforma fragment.'
)
LIBRARY_NOT_PLANAR = (
    'Cannot place library feature: {face!r} is not planar.'
)
LIBRARY_UNMAPPED_REF = (
    'Cannot insert library feature: reference {ref!r} cannot be remapped.'
)
_REF_PARAM_KEYS = frozenset({
    'sketch', 'profile', 'spine', 'selector', 'selectors',
    'feature', 'features', 'bodies', 'sketch_start', 'sketch_end',
    'path_feature', 'guides', 'openings', 'operands',
    'plane', 'source_face',
})
_BUILTIN_PLANES = frozenset({
    'XY_plane', 'XZ_plane', 'YZ_plane', 'XY', 'XZ', 'YZ',
})


def _check_library_version(version) -> None:
    if version is None:
        return
    try:
        number = int(version)
    except (TypeError, ValueError):
        raise ValueError(
            LIBRARY_FEATURE_TABLE_BAD_VERSION.format(got=version)) from None
    if number > LIBRARY_FEATURE_FORMAT:
        raise ValueError(
            LIBRARY_FEATURE_TABLE_BAD_VERSION.format(got=version))


def _copy_library_insert_record(item) -> dict:
    """Detach one accepted insert record from caller-owned containers."""
    return copy.deepcopy(dict(item))


class LibraryFeatureMixin:
    """``Part.insert_library_feature``."""

    def _init_library_features(self) -> None:
        self._library_inserts = []

    def _migrate_library_features(self) -> None:
        data = self.__dict__
        if '_library_inserts' not in data or data['_library_inserts'] is None:
            data['_library_inserts'] = []

    def _snapshot_library_features(self) -> dict:
        return {
            'library_inserts': copy.deepcopy(
                getattr(self, '_library_inserts', None) or []),
        }

    def _restore_library_features(self, snapshot: dict) -> None:
        self._library_inserts = copy.deepcopy(
            snapshot.get('library_inserts') or [])

    def library_feature_table(self) -> dict:
        """Format field. Empty when nothing was inserted (old files)."""
        inserts = getattr(self, '_library_inserts', None) or []
        if not inserts:
            return {}
        return {
            'version': LIBRARY_FEATURE_FORMAT,
            'inserts': copy.deepcopy(inserts),
        }

    def apply_library_feature_table(self, payload) -> None:
        """Load insert metadata from a format-field table.

        A missing or empty payload is a no-op (old files). The
        feature nodes themselves live on the tree; this table is
        the insert record. A ``version`` greater than
        :data:`LIBRARY_FEATURE_FORMAT` refuses.
        """
        payload = _unwrap_table(payload, 'library_features')
        if not payload:
            return
        if not isinstance(payload, dict):
            raise TypeError(
                'Part.apply_library_feature_table requires a dict, '
                f'got {type(payload).__name__}.')
        _check_library_version(payload.get('version'))
        inserts = payload.get('inserts') or payload.get('library_features')
        if not inserts:
            return
        if not isinstance(inserts, (list, tuple)):
            raise TypeError(
                'Library-feature inserts must be a list, '
                f'got {type(inserts).__name__}.')
        # Convert and detach every row before undo or assignment. A
        # later-row dict()/deepcopy failure must leave stored inserts
        # and undo/redo unchanged.
        converted = [_copy_library_insert_record(item) for item in inserts]
        if not in_source_run_safe():
            self._push_undo()
        self._library_inserts = converted

    # ``insert_library_feature`` is registered as a ``@register_feature``
    # plugin in ``kenforma/features/insert_library_feature.py``.

    def _register_library_nodes(self, nodes) -> list:
        inserted = []
        for node in nodes:
            if getattr(node, 'method', '') == '':
                node.method = 'insert_library_feature'
            inserted.append(self._register_feature(node))
        return inserted


def _load_library_part(path: Path):
    try:
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(path))
    except Exception:
        return None
    if not getattr(result, 'success', False):
        return None
    part = getattr(result, 'part', None)
    if part is None:
        return None
    return part


def _remap_library_nodes(
    nodes, plane, prefix: str, used: set, *, allowed_refs=None,
) -> list:
    """Place library sketches on ``plane`` and uniquify colliding names.

    Every name and face identifier inside the inserted features is
    rewritten through the same rename map. A ref that would bind to
    the host instead of an inserted feature refuses
    :data:`LIBRARY_UNMAPPED_REF`.
    """
    host_names = set(used)
    lib_names = {getattr(node, 'name', '') for node in nodes}
    allowed = set(allowed_refs or ())
    collide = any(name in host_names for name in lib_names if name)
    rename = {}
    if collide:
        for node in nodes:
            old = getattr(node, 'name', '')
            candidate = f'{prefix}_{old}' if old else prefix
            n = 1
            while candidate in used or candidate in rename.values():
                n += 1
                candidate = f'{prefix}_{old}_{n}' if old else f'{prefix}_{n}'
            rename[old] = candidate
            used.add(candidate)

    for node in nodes:
        if rename:
            old = node.name
            node.name = rename.get(old, old)
        if getattr(node, 'kind', None) != 'sketch':
            continue
        params = dict(node.params or {})
        old_plane = params.get('plane_obj')
        plane_name = getattr(old_plane, 'name', None) or params.get('plane')
        if plane is not None and plane_name in (None, 'XY_plane', 'XY'):
            params['plane_obj'] = plane
            params['plane'] = getattr(plane, 'name', 'XY_plane')
            params['plane_offset'] = getattr(plane, 'offset', 0.0)
            node.params = params
            source = getattr(plane, 'source_face', None)
            if source:
                allowed.add(str(source))
            plane_id = getattr(plane, 'name', None)
            if plane_id:
                allowed.add(str(plane_id))
    _remap_inserted_refs(
        nodes, rename, lib_names, host_names, allowed, plane,
    )
    return nodes


def _remap_inserted_refs(
    nodes, rename, lib_names, host_names, allowed_refs, plane=None,
):
    """Rewrite every name/face ref on ``nodes`` through ``rename``.

    Raises :class:`ValueError` with :data:`LIBRARY_UNMAPPED_REF` when
    a ref would resolve to a host feature that was not inserted.
    """
    walker = _LibraryRefRemap(
        rename, lib_names, host_names, allowed_refs, placement_plane=plane,
    )
    for node in nodes:
        face = getattr(node, 'plane_source_face', None)
        if isinstance(face, str) and face:
            node.plane_source_face = walker.remap_string(face, as_ref=True)
        params = getattr(node, 'params', None)
        if params is None:
            continue
        remapped = walker.remap_value(params)
        if remapped is not params:
            node.params = remapped


class _LibraryRefRemap:
    """Walk params and rewrite feature / face identifiers."""

    def __init__(
        self, rename, lib_names, host_names, allowed_refs, *,
        placement_plane=None,
    ):
        self.rename = dict(rename or {})
        self.lib_names = set(lib_names or ())
        self.lib_names.update(self.rename.values())
        self.host_names = set(host_names or ())
        self.allowed_refs = set(allowed_refs or ())
        self.placement_plane = placement_plane
        self._rename_heads = sorted(
            (name for name in self.rename if name),
            key=len, reverse=True,
        )
        self._lib_heads = sorted(
            (name for name in self.lib_names if name),
            key=len, reverse=True,
        )
        self._host_heads = sorted(
            (name for name in self.host_names if name),
            key=len, reverse=True,
        )

    def remap_string(self, value: str, *, as_ref: bool = False) -> str:
        if not value:
            return value
        for old in self._rename_heads:
            if value == old or value.startswith(old + '.'):
                return self.rename[old] + value[len(old):]
        for name in self._lib_heads:
            if value == name or value.startswith(name + '.'):
                return value
        if self._is_allowed(value) or value in _BUILTIN_PLANES:
            return value
        for name in self._host_heads:
            if value == name or value.startswith(name + '.'):
                raise ValueError(LIBRARY_UNMAPPED_REF.format(ref=value))
        if as_ref or self._looks_like_name_ref(value):
            raise ValueError(LIBRARY_UNMAPPED_REF.format(ref=value))
        return value

    def _is_allowed(self, value: str) -> bool:
        for allowed in self.allowed_refs:
            if not allowed:
                continue
            if value == allowed or value.startswith(allowed + '.'):
                return True
        return False

    def _is_feature_ref(self, value: str) -> bool:
        heads = set(self._rename_heads) | set(self._lib_heads) | set(
            self._host_heads)
        if value in heads:
            return True
        return any(value.startswith(name + '.') for name in heads if name)

    @staticmethod
    def _looks_like_name_ref(value: str) -> bool:
        if not value or '.' not in value:
            return False
        head = value.split('.', 1)[0]
        return bool(head) and head[0].isalpha()

    def remap_value(self, value, *, as_ref: bool = False):
        if isinstance(value, str):
            return self.remap_string(value, as_ref=as_ref)
        if isinstance(value, dict):
            out = {}
            changed = False
            for key, item in value.items():
                key_is_ref = (
                    isinstance(key, str) and self._looks_like_name_ref(key))
                new_key = (
                    self.remap_string(key, as_ref=True) if key_is_ref else key)
                child_ref = (
                    (isinstance(key, str) and key in _REF_PARAM_KEYS)
                    or (isinstance(item, str) and self._looks_like_name_ref(item))
                )
                new_item = self.remap_value(item, as_ref=child_ref)
                if new_key != key or new_item is not item:
                    changed = True
                out[new_key] = new_item
            return out if changed else value
        if isinstance(value, list):
            out = [self.remap_value(item, as_ref=as_ref) for item in value]
            if len(out) != len(value) or any(
                    new is not old for new, old in zip(out, value)):
                return out
            return value
        if isinstance(value, tuple):
            out = tuple(self.remap_value(item, as_ref=as_ref) for item in value)
            return out if out != value else value
        if type(value).__name__ == 'ReferencePlane':
            return self._remap_reference_plane(value)
        ident = getattr(value, 'identifier', None)
        if isinstance(ident, str) and ident:
            rewritten = self.remap_string(ident, as_ref=True)
            if rewritten != ident and not self._try_set_attr(
                    value, 'identifier', rewritten):
                return rewritten
        name = getattr(value, 'name', None)
        if isinstance(name, str) and name and self._is_feature_ref(name):
            rewritten = self.remap_string(name, as_ref=True)
            if rewritten != name and not self._try_set_attr(
                    value, 'name', rewritten):
                return rewritten
        source = getattr(value, 'source_face', None)
        if isinstance(source, str) and source:
            rewritten = self.remap_string(source, as_ref=True)
            if rewritten != source:
                self._try_set_attr(value, 'source_face', rewritten)
        return value

    def _remap_reference_plane(self, plane):
        if plane is self.placement_plane:
            return plane
        source = getattr(plane, 'source_face', None)
        if not isinstance(source, str) or not source:
            return plane
        rewritten = self.remap_string(source, as_ref=True)
        if rewritten == source:
            return plane
        return replace(plane, source_face=rewritten)

    @staticmethod
    def _try_set_attr(obj, attr: str, rewritten: str) -> bool:
        try:
            setattr(obj, attr, rewritten)
        except Exception:
            return False
        return True
