"""Content-addressed in-memory Sub-DAG / Prefix B-Rep Checkpoint Cache.

Accelerates incremental parametric CAD rebuilds (e.g., editing a late feature
in a 50+ feature part like ``castle_dice_tower.kenforma``) from full O(N) B-Rep
re-evaluation down to O(N - k*) by caching intermediate ``TopoDS_Shape``
checkpoints keyed by chained SHA-256 prefix digests::

    H_k = sha256(H_{k-1} || feature_name || feature_kind || canonical_SI_params || sketch_digest)

Zero OCC imports at module load: ``BRepBuilderAPI_Copy`` is imported lazily
only when copying a live OCC ``TopoDS_Shape``.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import threading
from typing import Any, Sequence


@dataclass(frozen=True)
class SubDAGCheckpoint:
    """One cached intermediate solid checkpoint at feature index ``feature_index``."""

    digest: str
    feature_index: int
    feature_name: str
    shape: Any
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class SubDAGCacheStats:
    """Observability counters for :class:`SubDAGPrefixCache`."""

    hits: int
    misses: int
    stores: int
    evictions: int
    features_skipped: int
    entries: int
    max_entries: int

    def to_dict(self) -> dict[str, int]:
        return {
            'hits': self.hits,
            'misses': self.misses,
            'stores': self.stores,
            'evictions': self.evictions,
            'features_skipped': self.features_skipped,
            'entries': self.entries,
            'max_entries': self.max_entries,
        }


def _copy_occ_shape(shape: Any) -> Any:
    """Deep-copy an OCC ``TopoDS_Shape`` lazily; pass non-OCC mocks through."""
    if shape is None:
        return None
    if not hasattr(shape, 'ShapeType'):
        return shape
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy

    copier = BRepBuilderAPI_Copy(shape, True)
    return copier.Shape()


def _fallback_prefix_digests(part: Any) -> list[str]:
    """Deterministic fallback prefix digest chain if ``hashing`` raises."""
    features = getattr(part, '_features', None)
    if features is None:
        features = getattr(part, 'features', ())
    hasher = hashlib.sha256()
    hasher.update(b'kenforma-subdag-prefix|v1|fallback\n')
    out: list[str] = []
    for idx, node in enumerate(features or ()):
        name = getattr(node, 'name', f'f_{idx}')
        kind = getattr(node, 'kind', 'unknown')
        suppressed = bool(getattr(node, 'suppressed', False))
        params = getattr(node, 'params', {}) or {}
        items = sorted((str(k), repr(v)) for k, v in params.items())
        payload = f'{idx}|{name}|{kind}|{suppressed}|{items}\n'
        hasher.update(payload.encode('utf-8'))
        out.append(hasher.copy().hexdigest())
    return out


def compute_prefix_digests(part: Any) -> list[str]:
    """Compute chained SHA-256 prefix digests ``[H_0, H_1, ..., H_{N-1}]`` for *part*.

    Delegates to :func:`kenforma.geometry.hashing.prefix_geometry_hashes` so
    canonical SI parameters, sketch geometry, planes, and suppression state are
    hashed identically to Kenforma's geometry hash contract. Editing feature
    ``k`` leaves ``H_0 .. H_{k-1}`` byte-identical and invalidates ``H_k .. H_{N-1}``.
    """
    from kenforma.geometry.hashing import prefix_geometry_hashes

    try:
        return prefix_geometry_hashes(part)
    except Exception:
        return _fallback_prefix_digests(part)


class SubDAGPrefixCache:
    """Thread-safe LRU cache mapping chained feature prefix digests to B-Rep checkpoints."""

    def __init__(self, *, max_entries: int = 256, copy_on_store: bool = True, copy_on_restore: bool = True) -> None:
        if max_entries < 1:
            raise ValueError(f'max_entries must be >= 1, got {max_entries}')
        self._max_entries = int(max_entries)
        self._copy_on_store = bool(copy_on_store)
        self._copy_on_restore = bool(copy_on_restore)
        self._entries: OrderedDict[str, SubDAGCheckpoint] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0
        self._stores = 0
        self._evictions = 0
        self._features_skipped = 0

    @property
    def max_entries(self) -> int:
        return self._max_entries

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._hits = 0
            self._misses = 0
            self._stores = 0
            self._evictions = 0
            self._features_skipped = 0

    def stats(self) -> SubDAGCacheStats:
        with self._lock:
            return SubDAGCacheStats(
                hits=self._hits,
                misses=self._misses,
                stores=self._stores,
                evictions=self._evictions,
                features_skipped=self._features_skipped,
                entries=len(self._entries),
                max_entries=self._max_entries,
            )

    def store(
        self,
        digest: str,
        shape: Any,
        *,
        feature_index: int,
        feature_name: str,
        warnings: Sequence[str] = (),
    ) -> SubDAGCheckpoint:
        """Store a checkpoint solid for prefix *digest*, evicting LRU past ``max_entries``."""
        stored_shape = _copy_occ_shape(shape) if self._copy_on_store else shape
        ckpt = SubDAGCheckpoint(
            digest=str(digest),
            feature_index=int(feature_index),
            feature_name=str(feature_name),
            shape=stored_shape,
            warnings=tuple(warnings),
        )
        with self._lock:
            self._entries[ckpt.digest] = ckpt
            self._entries.move_to_end(ckpt.digest)
            self._stores += 1
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
                self._evictions += 1
        return ckpt

    def get(self, digest: str) -> SubDAGCheckpoint | None:
        with self._lock:
            ckpt = self._entries.get(digest)
            if ckpt is not None:
                self._entries.move_to_end(digest)
            return ckpt

    def find_longest_prefix(
        self,
        prefix_digests: Sequence[str],
        *,
        through_at_most: int | None = None,
    ) -> tuple[int, SubDAGCheckpoint] | None:
        """Find the highest index ``k* <= through_at_most`` whose prefix digest is cached."""
        if not prefix_digests:
            with self._lock:
                self._misses += 1
            return None
        upper = len(prefix_digests) - 1
        if through_at_most is not None:
            upper = min(upper, int(through_at_most))
        if upper < 0:
            with self._lock:
                self._misses += 1
            return None

        with self._lock:
            for idx in range(upper, -1, -1):
                digest = prefix_digests[idx]
                ckpt = self._entries.get(digest)
                if ckpt is not None:
                    self._entries.move_to_end(digest)
                    self._hits += 1
                    self._features_skipped += idx + 1
                    return idx, ckpt
            self._misses += 1
            return None

    def restore_shape(self, checkpoint: SubDAGCheckpoint) -> Any:
        """Return a safe copy of ``checkpoint.shape`` for downstream OCC booleans."""
        return _copy_occ_shape(checkpoint.shape) if self._copy_on_restore else checkpoint.shape


_DEFAULT_CACHE_LOCK = threading.Lock()
_DEFAULT_CACHE: SubDAGPrefixCache | None = None


def default_subdag_cache() -> SubDAGPrefixCache:
    """Return the process-wide default :class:`SubDAGPrefixCache` (LRU 256)."""
    global _DEFAULT_CACHE
    with _DEFAULT_CACHE_LOCK:
        if _DEFAULT_CACHE is None:
            _DEFAULT_CACHE = SubDAGPrefixCache(max_entries=256)
        return _DEFAULT_CACHE


def clear_default_subdag_cache() -> None:
    """Clear the process-wide default :class:`SubDAGPrefixCache`."""
    global _DEFAULT_CACHE
    with _DEFAULT_CACHE_LOCK:
        if _DEFAULT_CACHE is not None:
            _DEFAULT_CACHE.clear()
