"""Feature freeze bar — cache prefix geometry and refuse frozen edits.

``Part.freeze(after='Fillet3')`` parks a SolidWorks-style freeze bar
on that feature. Features up to and including it are frozen: they are
not rebuilt (cached geometry is reused) and edits refuse exactly.
``Part.unfreeze()`` clears the bar so the next rebuild ticks them
again.

Save format (``to_dict`` / pickle) is backward compatible: old dumps
omit ``freeze``. A reader that sees ``version`` greater than
:data:`FREEZE_FORMAT` refuses. Missing ``version`` is format 0.
"""

from __future__ import annotations

import weakref
from typing import Optional

from kenforma.part.feature_names import (
    AmbiguousFeatureName,
    FeatureNameError,
    ambiguous_name_message,
)


FREEZE_FORMAT = 1
FREEZE_TABLE_BAD_VERSION = (
    'Freeze table version {got!r} is not supported '
    f'(expected {FREEZE_FORMAT}).'
)
FREEZE_BROKEN = (
    "Cannot freeze after '{name}': feature '{broken}' is broken."
)
FREEZE_EDIT = "Cannot edit '{name}': the feature is frozen."

# In-memory prefix solids. OCC shapes are not pickled; a WeakKey
# map drops the cache when the Part is collected.
_FROZEN_SOLIDS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _brep_copy_type():
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
    return BRepBuilderAPI_Copy


def _independent_shape_copy(solid):
    """Independent OCC copy of ``solid``, or ``None``.

    A failed, incomplete, null, or aliased copy is a cache miss.
    The original is never returned.
    """
    if solid is None:
        return None
    try:
        copier = _brep_copy_type()(solid, True, False)
    except Exception:
        return None
    is_done = getattr(copier, 'IsDone', None)
    if callable(is_done):
        try:
            done = is_done()
        except Exception:
            return None
        if not done:
            return None
    try:
        copied = copier.Shape()
    except Exception:
        return None
    if copied is None or copied is solid:
        return None
    is_null = getattr(copied, 'IsNull', None)
    if callable(is_null):
        try:
            if is_null():
                return None
        except Exception:
            return None
    return copied


def _check_freeze_version(version) -> None:
    if version is None:
        return
    try:
        number = int(version)
    except (TypeError, ValueError):
        raise ValueError(FREEZE_TABLE_BAD_VERSION.format(got=version)) from None
    if number > FREEZE_FORMAT:
        raise ValueError(FREEZE_TABLE_BAD_VERSION.format(got=version))


class FreezeMixin:
    """``Part.freeze`` / ``unfreeze`` and the rebuild-count hook."""

    def _init_freeze(self) -> None:
        self._freeze_after = None
        self._frozen_geometry_ready = False
        self._freeze_force_rebuild = False

    def _migrate_freeze(self) -> None:
        data = self.__dict__
        data.setdefault('_freeze_after', None)
        data.setdefault('_frozen_geometry_ready', False)
        data.setdefault('_freeze_force_rebuild', False)

    def _snapshot_freeze(self) -> dict:
        return {
            'freeze_after': getattr(self, '_freeze_after', None),
            'frozen_geometry_ready': bool(
                getattr(self, '_frozen_geometry_ready', False)),
        }

    def _restore_freeze(self, snapshot: dict) -> None:
        new_after = snapshot.get('freeze_after')
        if new_after != getattr(self, '_freeze_after', None):
            self._invalidate_frozen_cache()
        self._freeze_after = new_after
        self._frozen_geometry_ready = bool(
            snapshot.get('frozen_geometry_ready', False))

    def _resolve_freeze_feature(self, after):
        """A live node for ``after``, or FeatureNameError."""
        from kenforma.part import FeatureNode

        if isinstance(after, FeatureNode):
            self._require_live_feature(after)
            return after
        if after is None:
            raise FeatureNameError(
                "Feature name None was not found. "
                f"Names that resolve: {self._freeze_names_that_resolve()}."
            )
        name = str(after)
        try:
            return self._feature_index[name]
        except KeyError as exc:
            raise FeatureNameError(str(exc)) from None
        except AmbiguousFeatureName as exc:
            raise FeatureNameError(ambiguous_name_message(exc)) from exc

    def _freeze_names_that_resolve(self) -> str:
        from kenforma.part.feature_names import names_that_resolve
        return ', '.join(names_that_resolve(self._features)) or 'none'

    def _freeze_through_index(self) -> Optional[int]:
        """Raw ``_features`` index of the freeze bar, or ``None``.

        Same numbering as :func:`~kenforma.part.feature_names.occurrence_of`
        (suppressed nodes keep their slots). The evaluator's apply
        loop uses that index as ``resume_after``.
        """
        name = getattr(self, '_freeze_after', None)
        if not name:
            return None
        try:
            node = self._feature_index[name]
        except (KeyError, AmbiguousFeatureName):
            return None
        for index, item in enumerate(self._features):
            if item is node:
                return index
        return None

    def _index_is_frozen(self, index) -> bool:
        through = self._freeze_through_index()
        if through is None or index is None:
            return False
        return index <= through

    def _feature_is_frozen(self, feature) -> bool:
        from kenforma.part import FeatureNode

        if not getattr(self, '_freeze_after', None):
            return False
        if not isinstance(feature, FeatureNode):
            try:
                feature = self._resolve_freeze_feature(feature)
            except FeatureNameError:
                return False
        for index, node in enumerate(self._features):
            if node is feature:
                return self._index_is_frozen(index)
        return False

    def _should_skip_frozen_rebuild(self, index) -> bool:
        return (
            self._index_is_frozen(index)
            and bool(getattr(self, '_frozen_geometry_ready', False))
        )

    def _refuse_frozen_feature_edit(self, feature) -> None:
        if self._feature_is_frozen(feature):
            name = getattr(feature, 'name', feature)
            raise ValueError(FREEZE_EDIT.format(name=name))

    def _invalidate_frozen_if_feature(self, feature) -> None:
        """Drop the prefix solid when ``feature`` sits at or before the bar."""
        if self._feature_is_frozen(feature):
            self._invalidate_frozen_cache()

    def _tick_rebuild(self, node) -> None:
        """Increment ``node.rebuild_count``.

        :class:`~kenforma.export.step.FeatureEvaluator` calls this
        from ``_apply_feature``, so the count is the number of times
        the node actually built. A frozen-prefix resume or a
        restored checkpoint does not tick.
        """
        node.rebuild_count = int(getattr(node, 'rebuild_count', 0) or 0) + 1

    def _invalidate_frozen_cache(self) -> None:
        """Drop the in-memory prefix solid. The bar itself is unchanged."""
        had = _FROZEN_SOLIDS.pop(self, None) is not None
        if had or getattr(self, '_frozen_geometry_ready', False):
            self._freeze_force_rebuild = True

    def _frozen_cache_key(self):
        """``(through_index, prefix_hash)`` for the current bar, or ``None``.

        A hash failure propagates. Callers turn the cache off and
        rebuild without a prefix solid; they must not store
        ``(through, None)``.
        """
        through = self._freeze_through_index()
        if through is None:
            return None
        from kenforma.geometry.hashing import prefix_geometry_hash
        return (through, prefix_geometry_hash(self, through))

    def _store_frozen_solid(self, solid) -> None:
        """Publish the completed frozen-prefix solid.

        The evaluator calls this once, after the freeze-bar feature
        applies, and only when every earlier prefix feature in that
        walk succeeded. The cache key is the bar, so a solid from an
        earlier index would be reused as the full prefix.

        A failed or invalid OCC copy is a cache miss: the working
        solid is not published, and any existing entry is dropped.
        """
        if solid is None:
            return
        try:
            key = self._frozen_cache_key()
        except Exception:
            self._invalidate_frozen_cache()
            return
        if key is None:
            self._invalidate_frozen_cache()
            return
        stored = _independent_shape_copy(solid)
        if stored is None:
            self._invalidate_frozen_cache()
            return
        _FROZEN_SOLIDS[self] = (key[0], key[1], stored)
        self._frozen_geometry_ready = True
        self._freeze_force_rebuild = False

    def _frozen_cache_entry(self):
        entry = _FROZEN_SOLIDS.get(self)
        if not isinstance(entry, tuple) or len(entry) != 3:
            if entry is not None:
                self._invalidate_frozen_cache()
            return None
        return entry

    def _frozen_solid(self):
        entry = self._frozen_cache_entry()
        if entry is None:
            return None
        through, prefix_hash, solid = entry
        try:
            key = self._frozen_cache_key()
        except Exception:
            self._invalidate_frozen_cache()
            return None
        if key is None or key != (through, prefix_hash):
            self._invalidate_frozen_cache()
            return None
        return solid

    def _copy_frozen_solid(self):
        """Independent copy of the cached prefix solid, or ``None``.

        A failed copy drops the cached original so it cannot be
        reused as shared mutable geometry. The freeze bar is
        unchanged.
        """
        solid = self._frozen_solid()
        if solid is None:
            return None
        copied = _independent_shape_copy(solid)
        if copied is None:
            self._invalidate_frozen_cache()
            return None
        return copied

    def _broken_feature_before(self, through_index: int):
        from kenforma.part import FeatureStatus

        for index, node in enumerate(self._features):
            if index > through_index:
                break
            if getattr(node, 'status', None) == FeatureStatus.ERROR:
                return node
        return None

    def freeze(self, after) -> None:
        """Freeze features up to and including ``after``.

        Frozen features are not rebuilt; cached geometry is reused.
        Edits to a frozen feature refuse exactly
        :data:`FREEZE_EDIT`. An unknown name raises
        :class:`FeatureNameError`. A broken feature at or before
        ``after`` refuses :data:`FREEZE_BROKEN`.
        """
        node = self._resolve_freeze_feature(after)
        through = None
        for index, item in enumerate(self._features):
            if item is node:
                through = index
                break
        broken = self._broken_feature_before(through)
        if broken is not None:
            raise ValueError(
                FREEZE_BROKEN.format(name=node.name, broken=broken.name))
        if getattr(self, '_freeze_after', None) != node.name:
            self._invalidate_frozen_cache()
        self._ensure_owned()
        if in_source_run_safe():
            self._freeze_after = node.name
            self._frozen_geometry_ready = True
            return
        self._push_undo()
        self._freeze_after = node.name
        self._frozen_geometry_ready = True

    def unfreeze(self) -> None:
        """Clear the freeze bar. The next rebuild ticks frozen features."""
        if getattr(self, '_freeze_after', None) is None:
            return
        self._ensure_owned()
        if not in_source_run_safe():
            self._push_undo()
        self._freeze_after = None
        self._frozen_geometry_ready = False
        self._invalidate_frozen_cache()

    @property
    def freeze_after(self) -> Optional[str]:
        """Feature name the freeze bar sits on, or ``None``."""
        return getattr(self, '_freeze_after', None)

    def rebuild(self) -> None:
        """Tick ``rebuild_count`` on every feature that is not frozen.

        Frozen features skip the increment when cached geometry is
        ready. ``unfreeze`` clears that cache so the next call ticks
        them again. :class:`~kenforma.export.step.FeatureEvaluator`
        ticks the same counter when it actually applies a node.
        """
        for index, node in enumerate(self._features):
            if self._should_skip_frozen_rebuild(index):
                continue
            self._tick_rebuild(node)
        if getattr(self, '_freeze_after', None) is not None:
            self._frozen_geometry_ready = True

    def freeze_table(self) -> dict:
        """Format field. Empty when the bar is down (old files)."""
        after = getattr(self, '_freeze_after', None)
        if not after:
            return {}
        return {
            'version': FREEZE_FORMAT,
            'after': after,
        }

    def apply_freeze_table(self, payload) -> None:
        """Load the freeze bar from a format-field table.

        A missing or empty payload is a no-op (old files). A
        ``version`` greater than :data:`FREEZE_FORMAT` refuses.
        """
        payload = _unwrap_table(payload, 'freeze')
        if not payload:
            return
        _check_freeze_version(
            payload.get('version', payload.get('freeze_format')))
        after = payload.get('after', payload.get('freeze_after'))
        if after:
            self.freeze(after=after)
        else:
            self.unfreeze()


def in_source_run_safe() -> bool:
    try:
        from kenforma.part.active import in_source_run
        return bool(in_source_run())
    except Exception:
        return False


def _unwrap_table(payload, key: str):
    if payload is None:
        return None
    if not isinstance(payload, dict):
        return payload
    nested = payload.get(key)
    if isinstance(nested, dict) and (
            'after' in nested or 'version' in nested
            or 'states' in nested or 'inserts' in nested):
        return nested
    return payload
