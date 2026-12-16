"""Per-feature prefix B-Rep checkpoint store & partial-rebuild resumption.

Caches intermediate ``TopoDS_Shape`` snapshots keyed by cumulative feature
prefix digests ``prefix_hashes[k]`` so editing feature ``#k`` of an N-feature
part resumes from checkpoint ``k - 1`` and only rebuilds ``k .. N - 1``.
All OCC imports are strictly lazy.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import threading
from typing import Any, Sequence


@dataclass(frozen=True)
class PrefixCheckpointEntry:
    digest: str
    feature_index: int
    feature_name: str
    shape: Any
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class PartialRebuildTelemetry:
    resumed_from_index: int
    features_skipped: int
    features_rebuilt: int
    checkpoints_stored: int
    total_features: int


def _clone_occ_shape(shape: Any) -> Any:
    if shape is None or not hasattr(shape, 'ShapeType'):
        return shape
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy

    return BRepBuilderAPI_Copy(shape, True).Shape()


class PrefixCheckpointStore:
    """Thread-safe LRU store of per-feature prefix B-Rep snapshots."""

    def __init__(self, *, max_entries: int = 512) -> None:
        if max_entries < 1:
            raise ValueError('max_entries must be >= 1')
        self._max_entries = int(max_entries)
        self._entries: OrderedDict[str, PrefixCheckpointEntry] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.stores = 0
        self.evictions = 0

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._entries)

    def find_longest_prefix(
        self,
        prefix_hashes: Sequence[str],
        *,
        through_at_most: int | None = None,
    ) -> tuple[int, PrefixCheckpointEntry] | None:
        """Return ``(idx, entry)`` for the deepest cached prefix ``<= through_at_most``."""
        if not prefix_hashes:
            return None
        hi = len(prefix_hashes) - 1
        if through_at_most is not None:
            hi = min(hi, int(through_at_most))
        with self._lock:
            for idx in range(hi, -1, -1):
                digest = prefix_hashes[idx]
                entry = self._entries.get(digest)
                if entry is not None:
                    self._entries.move_to_end(digest)
                    self.hits += 1
                    return idx, entry
            self.misses += 1
            return None

    def store(
        self,
        digest: str,
        shape: Any,
        *,
        feature_index: int,
        feature_name: str,
        warnings: Sequence[str] = (),
    ) -> None:
        cloned = _clone_occ_shape(shape)
        entry = PrefixCheckpointEntry(
            digest=digest,
            feature_index=int(feature_index),
            feature_name=str(feature_name),
            shape=cloned,
            warnings=tuple(str(w) for w in warnings),
        )
        with self._lock:
            self._entries[digest] = entry
            self._entries.move_to_end(digest)
            self.stores += 1
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
                self.evictions += 1

    def restore_shape(self, entry: PrefixCheckpointEntry) -> Any:
        return _clone_occ_shape(entry.shape)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_SEED_OR_BODY_CONSUMER_KINDS = frozenset({
    'union', 'difference', 'intersection', 'smooth_union',
    'mirror', 'mirror_part',
    'pattern_linear', 'pattern_circular', 'pattern_curve',
    'pattern_sketch', 'pattern_fill', 'pattern_table',
    'move_body', 'delete_body', 'split', 'split_part', 'intersect', 'derived',
    'import_step', 'import_iges', 'insert_part',
    'mounting_boss', 'snap_hook', 'snap_hook_groove', 'lip_groove', 'vent',
    'stud', 'indent',
})


def _has_downstream_seed_consumer(part: Any, resume_idx: int, stop_index: int | None) -> bool:
    """Return True if any feature after ``resume_idx`` needs earlier seed/body caches."""
    feats = getattr(part, '_features', None) or ()
    hi = len(feats) - 1 if stop_index is None else min(int(stop_index), len(feats) - 1)
    for idx in range(resume_idx + 1, hi + 1):
        kind = getattr(feats[idx], 'kind', None)
        if kind in _SEED_OR_BODY_CONSUMER_KINDS:
            return True
    return False


class EvalPrefixCheckpointMixin:
    """FeatureEvaluator mixin for per-feature prefix checkpoint resumption."""

    @property
    def partial_rebuild_telemetry(self) -> PartialRebuildTelemetry | None:
        """Return telemetry from the last ``evaluate()`` call."""
        return getattr(self, '_last_partial_rebuild_telemetry', None)

    def _try_resume_prefix_checkpoint(
        self,
        prefix_hashes: Sequence[str] | None,
        stop_index: int | None,
    ) -> tuple[int, Any]:
        store = getattr(self, '_prefix_checkpoints', None)
        if store is None or prefix_hashes is None:
            return -1, None
        max_probe = stop_index
        if not getattr(self, '_prefix_checkpoints_explicit', True):
            # Default-on prefix cache is strictly for partial rebuilds (never
            # whole-part hits, which belong to load_evaluated / persistent_cache).
            strict_cap = len(prefix_hashes) - 2
            if strict_cap < 0:
                return -1, None
            max_probe = strict_cap if max_probe is None else min(int(max_probe), strict_cap)
        hit = store.find_longest_prefix(prefix_hashes, through_at_most=max_probe)
        if hit is None:
            return -1, None
        hit_idx, entry = hit
        if stop_index is not None and hit_idx > stop_index:
            return -1, None
        if _has_downstream_seed_consumer(self._part, hit_idx, stop_index):
            return -1, None
        self._last_prefix_resume_index = hit_idx
        self._warnings.extend(entry.warnings)
        return hit_idx, store.restore_shape(entry)

    def _record_prefix_checkpoint(
        self,
        index: int | None,
        node: Any,
        current_solid: Any,
        prefix_hashes: Sequence[str] | None,
        prefix_failed: bool,
    ) -> bool:
        store = getattr(self, '_prefix_checkpoints', None)
        if (
            store is None
            or index is None
            or prefix_hashes is None
            or prefix_failed
            or current_solid is None
            or self._imported_shapes
            or self._surface_bodies
            or index >= len(prefix_hashes)
        ):
            return False
        store.store(
            prefix_hashes[index],
            current_solid,
            feature_index=index,
            feature_name=getattr(node, 'name', f'feature_{index}'),
            warnings=tuple(self._warnings),
        )
        return True
