"""Suppress, delete, rollback, and copy helpers extracted from Part."""

from __future__ import annotations

import copy
import enum
import pathlib
import sys
import types
from typing import TYPE_CHECKING, Optional

import numpy as np

from kenforma.part._part_history_containers import (
    FrozenParamDict,
    FrozenParamList,
    _HistoryAwareChildren,
    _HistoryAwareParams,
)
from kenforma.part._part_models import FeatureNode
from kenforma.part._part_undo_core import _preserve_config_ids
from kenforma.part.active import (
    force_full_registry_rebuild_enabled,
    in_source_run,
)
from kenforma.part.feature_names import (
    AmbiguousFeatureName,
    FeatureNameError,
    OccurrenceFeatureIndex,
    ambiguous_name_message,
)

if TYPE_CHECKING:
    from kenforma.part import Part

_ATOMIC_TYPES = frozenset({
    int, float, str, bool, type(None), bytes, complex,
    types.FunctionType, types.BuiltinFunctionType, type,
})
_IMMUTABLE_STATIC_BASES = (enum.Enum, pathlib.PurePath)
_IMMUTABLE_CLS_CACHE: dict[type, bool] = {}
_PLAIN_DICT_CLS_CACHE: dict[type, bool] = {}
_PLAIN_DICT_SUBCLS_CACHE: dict[type, bool] = {}
_SLOTS_CLS_CACHE: dict[type, Optional[tuple[tuple[str, ...], bool]]] = {}
_DYNAMIC_IMMUTABLE_MODS = (
    ('pint.facets.plain.unit', ('PlainUnit',)),
    ('pint.facets.plain.quantity', ('PlainQuantity',)),
    ('pint.util', ('UnitsContainer', 'udict')),
    ('sympy.core.basic', ('Basic',)),
    ('OCC.Core.TopoDS', ('TopoDS_Shape',)),
)
_PLAIN_DICT_TYPES = frozenset({dict, FrozenParamDict, _HistoryAwareParams})
_PLAIN_LIST_TYPES = frozenset({list, FrozenParamList, _HistoryAwareChildren})
_FEATURE_NODE_SKIP = frozenset({'_owning_part_ref', '_config_id'})
_PART_DEEP_COPY_SKIP = frozenset({
    '_undo_group_depth',
    '_undo_group_label',
    '_undo_group_dirty',
    '_undo_group_tokens',
    '_undo_group_savepoints',
    '_feature_index',
    '_history_changed_hooks',
    '_cow_shared',
    '_cow_migrated_nodes',
})


def _is_immutable_type(cls: type) -> bool:
    cached = _IMMUTABLE_CLS_CACHE.get(cls)
    if cached is not None:
        return cached
    if issubclass(cls, _IMMUTABLE_STATIC_BASES):
        _IMMUTABLE_CLS_CACHE[cls] = True
        return True
    for mod_name, attr_names in _DYNAMIC_IMMUTABLE_MODS:
        mod = sys.modules.get(mod_name)
        if mod is None:
            continue
        for attr in attr_names:
            base = getattr(mod, attr, None)
            if isinstance(base, type) and issubclass(cls, base):
                _IMMUTABLE_CLS_CACHE[cls] = True
                return True
    _IMMUTABLE_CLS_CACHE[cls] = False
    return False


def _is_plain_dict_class(cls: type) -> bool:
    cached = _PLAIN_DICT_CLS_CACHE.get(cls)
    if cached is not None:
        return cached
    plain = (
        getattr(cls, '__dictoffset__', 0) != 0
        and not issubclass(cls, (dict, list, set, frozenset, tuple))
        and cls.__reduce_ex__ is object.__reduce_ex__
        and getattr(cls, '__deepcopy__', None) is None
        and getattr(cls, '__getstate__', object.__getstate__) is object.__getstate__
        and getattr(cls, '__setstate__', None) is None
        and not any(base.__dict__.get('__slots__') for base in cls.__mro__)
    )
    _PLAIN_DICT_CLS_CACHE[cls] = plain
    return plain


def _is_plain_dict_subclass(cls: type) -> bool:
    cached = _PLAIN_DICT_SUBCLS_CACHE.get(cls)
    if cached is not None:
        return cached
    plain = (
        issubclass(cls, dict)
        and cls.__reduce_ex__ is object.__reduce_ex__
        and getattr(cls, '__deepcopy__', None) is None
        and getattr(cls, '__getstate__', object.__getstate__) is object.__getstate__
        and getattr(cls, '__setstate__', None) is None
    )
    _PLAIN_DICT_SUBCLS_CACHE[cls] = plain
    return plain


def _slots_spec(cls: type) -> Optional[tuple[tuple[str, ...], bool]]:
    cached = _SLOTS_CLS_CACHE.get(cls, False)
    if cached is not False:
        return cached
    if (issubclass(cls, (dict, list, set, frozenset, tuple))
            or cls.__reduce_ex__ is not object.__reduce_ex__
            or getattr(cls, '__deepcopy__', None) is not None
            or getattr(cls, '__getstate__', object.__getstate__) is not object.__getstate__
            or getattr(cls, '__setstate__', None) is not None):
        _SLOTS_CLS_CACHE[cls] = None
        return None
    slot_names: list[str] = []
    has_dict = False
    for base in cls.__mro__:
        raw = base.__dict__.get('__slots__')
        if not raw:
            continue
        items = (raw,) if isinstance(raw, str) else raw
        for name in items:
            if name == '__dict__':
                has_dict = True
            elif name != '__weakref__' and name not in slot_names:
                slot_names.append(name)
    spec = (tuple(slot_names), has_dict) if slot_names else None
    _SLOTS_CLS_CACHE[cls] = spec
    return spec


def fast_deepcopy(obj):
    """Deep-copy ``obj`` via :func:`_fast_deepcopy` with a fresh memo dict."""
    return obj if type(obj) in _ATOMIC_TYPES else _fast_deepcopy(obj, {})


def _fast_deepcopy(obj, memo: dict):
    """Fast deep copy for Part graphs: skips atomics, immutables, and BREP pickles."""
    cls = type(obj)
    if cls in _ATOMIC_TYPES:
        return obj
    if cls is tuple:
        if not obj:
            return obj
        changed = False
        out = []
        for item in obj:
            c = item if type(item) in _ATOMIC_TYPES else _fast_deepcopy(item, memo)
            if c is not item:
                changed = True
            out.append(c)
        if not changed:
            return obj
        res = tuple(out)
        memo[id(obj)] = res
        return res
    oid = id(obj)
    hit = memo.get(oid)
    if hit is not None:
        return hit
    if cls in _PLAIN_DICT_TYPES:
        res_dict: dict = {}
        memo[oid] = res_dict
        for k, v in obj.items():
            ck = k if type(k) in _ATOMIC_TYPES else _fast_deepcopy(k, memo)
            cv = v if type(v) in _ATOMIC_TYPES else _fast_deepcopy(v, memo)
            res_dict[ck] = cv
        return res_dict
    if cls in _PLAIN_LIST_TYPES:
        res_list: list = []
        memo[oid] = res_list
        res_list.extend(
            item if type(item) in _ATOMIC_TYPES else _fast_deepcopy(item, memo)
            for item in obj
        )
        return res_list
    imm = _IMMUTABLE_CLS_CACHE.get(cls)
    if imm is None:
        imm = _is_immutable_type(cls)
    if imm:
        # Guard Pint Quantity wrapping a mutable ndarray
        mag = getattr(obj, '_magnitude', None)
        if mag is None or type(mag) in _ATOMIC_TYPES:
            return obj
    if cls is set:
        res_set = {
            item if type(item) in _ATOMIC_TYPES else _fast_deepcopy(item, memo)
            for item in obj
        }
        memo[oid] = res_set
        return res_set
    if cls is frozenset:
        if all(type(item) in _ATOMIC_TYPES for item in obj):
            return obj
        res_fset = frozenset(_fast_deepcopy(item, memo) for item in obj)
        memo[oid] = res_fset
        return res_fset
    if cls is types.MethodType:
        res_m = types.MethodType(
            obj.__func__, _fast_deepcopy(obj.__self__, memo),
        )
        memo[oid] = res_m
        return res_m
    if cls is np.ndarray:
        res_arr = obj.copy()
        memo[oid] = res_arr
        return res_arr
    if cls is FeatureNode:
        clone = FeatureNode.__new__(FeatureNode)
        memo[oid] = clone
        clone.__dict__.update({
            k: (v if type(v) in _ATOMIC_TYPES else _fast_deepcopy(v, memo))
            for k, v in obj.__dict__.items()
            if k not in _FEATURE_NODE_SKIP
        })
        return clone
    if cls.__name__ == 'Sketch' and cls.__module__ == 'kenforma.sketch._sketch':
        clone = cls.__new__(cls)
        memo[oid] = clone
        clone.__dict__.update({
            k: (v if type(v) in _ATOMIC_TYPES else _fast_deepcopy(v, memo))
            for k, v in obj.__getstate__().items()
        })
        return clone
    plain = _PLAIN_DICT_CLS_CACHE.get(cls)
    if plain is None:
        plain = _is_plain_dict_class(cls)
    if plain:
        clone = cls.__new__(cls)
        memo[oid] = clone
        clone.__dict__.update({
            k: (v if type(v) in _ATOMIC_TYPES else _fast_deepcopy(v, memo))
            for k, v in obj.__dict__.items()
        })
        return clone
    if isinstance(obj, tuple) and hasattr(cls, '_fields'):
        changed = False
        out = []
        for item in obj:
            c = item if type(item) in _ATOMIC_TYPES else _fast_deepcopy(item, memo)
            if c is not item:
                changed = True
            out.append(c)
        if not changed:
            return obj
        res_nt = cls(*out)
        memo[oid] = res_nt
        return res_nt
    plain_dsub = _PLAIN_DICT_SUBCLS_CACHE.get(cls)
    if plain_dsub is None:
        plain_dsub = _is_plain_dict_subclass(cls)
    if plain_dsub:
        clone = cls.__new__(cls)
        memo[oid] = clone
        for k, v in dict.items(obj):
            ck = k if type(k) in _ATOMIC_TYPES else _fast_deepcopy(k, memo)
            cv = v if type(v) in _ATOMIC_TYPES else _fast_deepcopy(v, memo)
            dict.__setitem__(clone, ck, cv)
        if hasattr(obj, '__dict__'):
            clone.__dict__.update({
                k: (v if type(v) in _ATOMIC_TYPES else _fast_deepcopy(v, memo))
                for k, v in obj.__dict__.items()
            })
        return clone
    slots_info = _SLOTS_CLS_CACHE.get(cls, False)
    if slots_info is False:
        slots_info = _slots_spec(cls)
    if slots_info is not None:
        slot_names, has_dict = slots_info
        clone = cls.__new__(cls)
        memo[oid] = clone
        for name in slot_names:
            try:
                val = getattr(obj, name)
            except AttributeError:
                continue
            object.__setattr__(
                clone, name,
                val if type(val) in _ATOMIC_TYPES else _fast_deepcopy(val, memo),
            )
        if has_dict and hasattr(obj, '__dict__'):
            clone.__dict__.update({
                k: (v if type(v) in _ATOMIC_TYPES else _fast_deepcopy(v, memo))
                for k, v in obj.__dict__.items()
            })
        return clone
    return copy.deepcopy(obj, memo)


class PartRollbackCopyMixin:
    """Suppress, delete, rollback, and copy helpers extracted from Part."""

    def suppress(self, feature: 'FeatureNode | str') -> None:
        """Suppress a feature — exclude it from rebuild. Reversible.

        A node is the program API. It records one undo entry through
        ``_push_undo``. An open ``undo_group`` folds that call into
        the group. A string is the file form. It calls
        :meth:`get_feature` and, while a ``.kenforma`` file is
        running, pushes no undo entry. An unknown name during that
        run is pending. The same call from the program API raises
        ``FeatureNameError`` and records nothing.

        A datum or a geometric tolerance declared on one of this
        feature's faces is **suspended**, not lost and not an error:
        the rebuild below warns naming the face and the feature, the
        declaration stays in :attr:`datums` / :attr:`tolerances`, and
        :attr:`suspended_annotations` lists it until ``unsuppress``.
        Andrew's decision of 2026-09-08 — suppressing is a normal,
        reversible edit and losing a datum table to it is not
        proportionate. A draft export renders such a part and warns; a
        release refuses it.

        The node must be a member of this part's tree. A handle kept
        across undo or an aborted :meth:`undo_group` is stale:
        re-resolve it by name after an exception or undo.
        """
        if isinstance(feature, str):
            self._suppress_named(feature, suppressed=True)
            return
        feature = self._resolve_cow_handle(feature)
        self._require_live_feature(feature)
        self._assert_datum_deactivation_ok(feature, action='suppress')
        idx = next(i for i, f in enumerate(self._features) if f is feature)
        if self._ensure_owned():
            feature = self._features[idx]
        self._push_undo()
        self._set_suppressed_and_rebuild(feature, True)

    def unsuppress(self, feature: 'FeatureNode | str') -> None:
        """Restore a suppressed feature.

        Anything :meth:`suppress` suspended comes back here, without
        bookkeeping: the rebuild finds the faces ACTIVE again and the
        suspension table is recomputed without them. The string form
        follows the same name rules as :meth:`suppress`.

        The node must still be in this part's tree. Re-resolve a
        handle by name after an exception or undo.
        """
        if isinstance(feature, str):
            self._suppress_named(feature, suppressed=False)
            return
        feature = self._resolve_cow_handle(feature)
        self._require_live_feature(feature)
        idx = next(i for i, f in enumerate(self._features) if f is feature)
        if self._ensure_owned():
            feature = self._features[idx]
        self._push_undo()
        self._set_suppressed_and_rebuild(feature, False)

    def _suppress_named(self, name: str, *, suppressed: bool) -> None:
        """String form. No undo entry. A miss is pending only in a file."""
        from kenforma.part.active import in_source_run

        self._ensure_owned()

        try:
            node = self.get_feature(name)
        except AmbiguousFeatureName as exc:
            raise FeatureNameError(ambiguous_name_message(exc)) from exc
        if node is None:
            if in_source_run():
                if name not in self._pending_suppress:
                    self._pending_suppress.append(name)
                return
            raise FeatureNameError(f"No feature is named {name!r}.")
        if suppressed:
            self._assert_datum_deactivation_ok(node, action='suppress')
        self._set_suppressed_and_rebuild(node, suppressed)

    def _set_suppressed_and_rebuild(self, node, suppressed: bool) -> None:
        """Flip ``suppressed`` and rebuild, or restore the flag on refusal."""
        from kenforma.part.configuration import feature_config_key

        previous = bool(getattr(node, 'suppressed', False))
        key = feature_config_key(self, node)
        cfg = self._require_configuration(self._active_configuration)
        had = key in cfg.suppress_overrides
        previous_override = cfg.suppress_overrides.get(key)
        file_ids = getattr(self, '_file_suppressed_ids', None)
        file_had = file_ids is not None and id(node) in file_ids

        def restore():
            node.suppressed = previous
            if had:
                cfg.suppress_overrides[key] = previous_override
            else:
                cfg.suppress_overrides.pop(key, None)
            if file_ids is not None:
                if file_had:
                    file_ids.add(id(node))
                else:
                    file_ids.discard(id(node))

        node.suppressed = suppressed
        self._record_active_suppress(node, suppressed)
        if in_source_run() and file_ids is not None:
            if suppressed:
                file_ids.add(id(node))
            else:
                file_ids.discard(id(node))
        self._invalidate_frozen_if_feature(node)
        self._rebuild_or_restore(restore, always=True)

    def _refuse_delete_of_linked_source(self, node) -> None:
        """Raise ``missing_source`` before a delete that linked curves need."""
        from kenforma.sketch._linked import (
            LINKED_SOURCE_MISSING,
            LinkedError,
            _linked_sketches,
            _source_node,
            linked_entities,
        )

        for sketch in _linked_sketches(self):
            for entity in linked_entities(sketch):
                ident = str(getattr(entity, 'link_source', '') or '')
                if not ident:
                    continue
                if _source_node(self, ident) is node:
                    kind = str(
                        getattr(entity, 'link_kind', '') or 'linked_curve')
                    raise LinkedError(
                        LINKED_SOURCE_MISSING.format(op=kind, ident=ident),
                        code='missing_source')

    def _rebuild_or_restore(self, restore, *, always: bool = False) -> None:
        """Rebuild after a tree edit; ``restore`` then rebuild on refusal."""
        try:
            if always or force_full_registry_rebuild_enabled() or not in_source_run():
                self._rebuild_face_registry()
            else:
                self._mark_face_registry_dirty()
        except Exception:
            restore()
            try:
                self._rebuild_face_registry()
            except Exception:
                pass
            raise

    def _pending_suppress_claimed_by(self, node: FeatureNode) -> Optional[str]:
        """A pending suppress name this registration would resolve, or None.

        Checked before the node is stored, so a refusal leaves the
        flag and the undo stack untouched.
        """
        pending = list(getattr(self, '_pending_suppress', ()) or ())
        if not pending:
            return None
        trial = list(self._features) + [node]
        index = OccurrenceFeatureIndex(trial)
        for name in pending:
            try:
                found = index[name]
            except KeyError:
                continue
            except AmbiguousFeatureName:
                return name
            if found is node:
                return name
        return None

    def delete_feature(self, feature) -> None:
        """Remove ``feature`` from the tree.

        Configuration overrides for the removed node stay on the
        table and become stale. Pass a live node or a name.
        """
        node = self._resolve_config_feature(feature)
        self._refuse_frozen_feature_edit(node)
        from kenforma.part._derived_sketch import refuse_delete_source
        refuse_delete_source(self, node)
        self._assert_datum_deactivation_ok(node, action='delete')
        self._refuse_delete_of_linked_source(node)
        index = self._features.index(node)
        if self._ensure_owned():
            node = self._features[index]
        self._push_undo()
        axes = dict(getattr(self, '_datum_axes', {}) or {})
        points = dict(getattr(self, '_datum_points', {}) or {})
        csys = dict(getattr(self, '_datum_csys', {}) or {})

        def restore():
            if node not in self._features:
                self._features.insert(index, node)
            self._datum_axes = dict(axes)
            self._datum_points = dict(points)
            self._datum_csys = dict(csys)
            self._feature_index = OccurrenceFeatureIndex(self._features)

        self._features.remove(node)
        self._forget_reference_datum(node)
        self._feature_index = OccurrenceFeatureIndex(self._features)
        self._rebuild_or_restore(restore)

    def insert_feature(self, node: 'FeatureNode', *, before) -> 'FeatureNode':
        """Register ``node`` immediately before ``before``.

        ``before`` is a live node or a name. The inserted node gets
        its own configuration id. Use this rather than mutating
        ``_features``.
        """
        if not isinstance(node, FeatureNode):
            raise TypeError(
                f'insert_feature requires a FeatureNode, '
                f'got {type(node).__name__}.'
            )
        return self._register_feature(node, before=before)

    def rollback_to(self, feature, *, record: bool = True) -> None:
        """
        Roll feature tree back to a given feature (SolidWorks-style rollback bar).
        Features after the target are excluded from rebuild.
        Pass None to clear the rollback.

        ``record=True`` (the default) pushes the program undo stack —
        the DSL / Edit ▸ Undo path. The feature-tree chrome marker
        passes ``record=False`` so exploring the bar does not steal
        Ctrl+Z; ``load_part`` uses the same hook so a restore after
        the rebuild the bar already asked for does not push either.

        The bar parks on an occurrence, the same way the face registry
        and ``_feature_index`` do. A feature node is that node
        (identity). An integer is a position in ``_features``. A name
        is the only feature that carries it — a unique name parks
        where it always has. ``Rib.occ_2`` parks on that occurrence.
        A bare name that occurs more than once raises
        :class:`AmbiguousFeatureName` (a ``ValueError``) rather than
        parking on the first. A ``.kenforma`` file that calls
        ``rollback_to('Rib')`` on a repeated name now errors; pass
        the stem, the feature node, or its index.

        DSL usage::

            part.rollback_to('Boss1')   # rebuild stops after Boss1
            part.rollback_to(Cut1)       # rebuild stops after Cut1
            part.rollback_to(None)       # full rebuild
        """
        if isinstance(feature, FeatureNode):
            feature = self._resolve_cow_handle(feature)
            self._require_live_feature(feature)
        # Resolve before any history write. A missing name must not
        # push an entry or clear redo, grouped or not.
        index = self._rollback_index_for(feature)
        self._assert_datum_deactivation_ok(
            None, action='rollback', rollback_index=index)
        self._ensure_owned()
        if record:
            self._push_undo()
        self._rollback_index = index
        self._rebuild_face_registry()

    def _rollback_index_for(self, feature) -> Optional[int]:
        """Index the bar would move to. ``None`` clears it.

        Raises ``ValueError`` when ``feature`` names nothing in this
        part. Callers record undo only after this returns.
        """
        if feature is None:
            return None
        return self._rollback_occurrence(feature)

    def _rollback_occurrence(self, feature) -> int:
        """Position the rollback bar parks on.

        A node is matched by identity, an int by position, a name
        or ``Name.occ_N`` stem by the feature index. A bare name
        resolves only when one non-sketch feature carries it.
        """
        if isinstance(feature, FeatureNode):
            for index, node in enumerate(self._features):
                if node is feature:
                    return index
            raise ValueError(
                f"Feature '{feature.name}' is not in part '{self.name}'"
            )
        if isinstance(feature, int) and not isinstance(feature, bool):
            if feature < 0 or feature >= len(self._features):
                raise ValueError(
                    f"Feature position {feature} is not in part '{self.name}'"
                )
            return feature
        try:
            node = self._feature_index[feature]
        except KeyError as exc:
            detail = exc.args[0] if exc.args else (
                f"Feature {feature!r} not found in part {self.name!r}"
            )
            raise ValueError(str(detail)) from None
        for index, candidate in enumerate(self._features):
            if candidate is node:
                return index
        raise ValueError(
            f"Feature {feature!r} not found in part {self.name!r}"
        )

    def clear_rollback(self, *, record: bool = True) -> None:
        """Remove rollback bar — all features active."""
        self._ensure_owned()
        if record:
            self._push_undo()
        self._rollback_index = None
        self._rebuild_face_registry()

    def cow_copy(self) -> 'Part':
        """O(1) shallow copy-on-write shell sharing read-only prototype internals.

        Returns a distinct ``Part`` object (``clone is not self``) with
        ``_kenforma_share_brep = True`` and fresh undo-group state. Any
        subsequent mutating operation on either ``self`` or ``clone``
        materializes an independent deep copy via :meth:`_ensure_owned`
        before writing, preserving 100% per-instance isolation while
        eliminating eager ``_fast_deepcopy`` overhead on assembly loads.
        """
        clone = self.__class__.__new__(self.__class__)
        for key, value in self.__dict__.items():
            if key in _PART_DEEP_COPY_SKIP or key.startswith('_cached_'):
                continue
            clone.__dict__[key] = value
        if '_feature_index' in self.__dict__:
            clone.__dict__['_feature_index'] = self.__dict__['_feature_index']
        clone._history_changed_hooks = []
        clone._reset_undo_group_state()
        clone._kenforma_share_brep = True
        clone.__dict__['_cow_shared'] = True
        self.__dict__['_cow_shared'] = True
        return clone

    def _resolve_cow_handle(self, feature):
        """Translate a pre-CoW FeatureNode handle to this Part's owned node."""
        migrated = self.__dict__.get('_cow_migrated_nodes')
        if migrated:
            mapped = migrated.get(id(feature))
            if mapped is not None:
                return mapped
        return feature

    def _ensure_owned(self) -> bool:
        """Materialize a deep copy in-place if this Part is copy-on-write shared.

        Returns ``True`` iff a copy was materialized, ``False`` on the
        common already-owned fast path.
        """
        if not self.__dict__.get('_cow_shared', False):
            return False
        old_features = list(self.__dict__.get('_features') or ())
        fresh = self.__deepcopy__({})
        self.__dict__.clear()
        self.__dict__.update(fresh.__dict__)
        self._prepare_independent_copy()
        self.__dict__['_cow_shared'] = False
        import weakref
        owner_ref = weakref.ref(self)
        new_features = self.__dict__.get('_features') or ()
        for feat in new_features:
            object.__setattr__(feat, '_owning_part_ref', owner_ref)
        for feats in self._history_feature_lists():
            for feat in feats:
                object.__setattr__(feat, '_owning_part_ref', owner_ref)
        if len(old_features) == len(new_features):
            self.__dict__['_cow_migrated_nodes'] = {
                id(old): new for old, new in zip(old_features, new_features)
            }
        return True

    def independent_copy(self) -> 'Part':
        """A second Part with the same geometry and its own mutable state.

        ``Assembly.insert`` memoises a part file by executing it once
        and handing each insert site one of these copies. A UI rollback
        (``rollback_to``), a suppress, or any other edit stays on that
        copy: it does not change another instance, another insert site
        that shares the memo entry, or the memoised prototype. The
        prototype is never handed out.

        Component patterns do not use this. ``Assembly._clone_instance``
        still shares the seed's Part across the pattern on purpose:
        those copies are one component placed many times, not many
        inserts.

        The copy is marked so evaluated B-reps of identical geometry
        can share one local solid (``kenforma.geometry.brep_cache``).
        The mark is not a pose. Placement stays on the ``PartInstance``.

        An open :meth:`undo_group` is not copied. The clone starts at
        depth 0, with no label, not dirty, and empty savepoint and
        token stacks, so ``undo()`` on it records its own mutations.
        """
        cloned = self.__deepcopy__({})
        cloned._prepare_independent_copy()
        return cloned

    def _prepare_independent_copy(self) -> None:
        """Mark this Part after ``independent_copy``: share B-rep, reset undo.

        Every memoised insert is an ``independent_copy``, so every
        instance — including the first — goes through here and can
        reuse the cached solid the same way later copies do.
        """
        registry = getattr(self, '_face_registry_store', None)
        if registry is not None:
            registry._part = self
        registration = getattr(self, '_registration_registry_store', None)
        if registration is not None:
            registration._part = self
        self._reset_undo_group_state()
        self._kenforma_share_brep = True

    def __deepcopy__(self, memo: dict) -> 'Part':
        """Deep copy, then drop any open undo group.

        History stacks are copied. Group depth, label, dirty flag,
        savepoints, and tokens are not copied at all: a clone is
        not inside the source's group, and an open savepoint is a
        full snapshot that would only be discarded. Values are
        written on the instance dict so a property of the same
        name is not invoked.

        ``_feature_index`` is rebuilt from the copied features.
        Copying the index itself binds every name twice.
        """
        clone = self.__class__.__new__(self.__class__)
        memo[id(self)] = clone
        # Copy _features first so _undo_stack / _redo_stack snapshots reuse
        # the cloned FeatureNode entries already registered in memo.
        features = self.__dict__.get('_features')
        if features is not None:
            clone.__dict__['_features'] = _fast_deepcopy(features, memo)
        for key, value in self.__dict__.items():
            if (key == '_features' or key in _PART_DEEP_COPY_SKIP
                    or key.startswith('_cached_')):
                continue
            clone.__dict__[key] = (
                value if type(value) in _ATOMIC_TYPES
                else _fast_deepcopy(value, memo)
            )
        clone._feature_index = OccurrenceFeatureIndex(
            getattr(clone, '_features', ()))
        clone._history_changed_hooks = []
        clone._reset_undo_group_state()
        _preserve_config_ids(
            getattr(self, '_features', ()) or (),
            getattr(clone, '_features', ()) or (),
        )
        for node in getattr(clone, '_features', ()) or ():
            clone._watch_node(node)
        return clone

    @property
    def rollback_index(self) -> Optional[int]:
        """Current rollback position (None = all features active)."""
        return getattr(self, '_rollback_index', None)

    @property
    def rollback_feature_name(self) -> Optional[str]:
        """Name of the feature the rollback bar is parked after, or None."""
        rb = getattr(self, '_rollback_index', None)
        if rb is None:
            return None
        features = getattr(self, '_features', ())
        if rb < 0 or rb >= len(features):
            return None
        return features[rb].name
