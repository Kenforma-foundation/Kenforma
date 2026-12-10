"""Freeze-bar prefix snapshot cache & missing-reference ghosting engine (Sprint 106 Track 1).

Implements SolidWorks/NX Freeze Bar & Missing-Reference Ghosting parity:
- Parks a freeze bar after a named feature, hashes the frozen prefix, caches
  its topological snapshot, skips rebuilding frozen features, and blocks edits
  above the freeze bar with ``FrozenFeatureEditError``.
- Preserves last-known geometric descriptors ("ghost geometry") for missing
  face/edge references and ranks active candidate faces for automatic
  re-attachment using centroid, normal, area, and surface-type similarity.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Sequence


class FrozenFeatureEditError(RuntimeError):
    """Raised when attempting to edit a feature parked above the freeze bar."""


@dataclass(frozen=True)
class FaceDescriptor:
    """Lightweight geometric/topological signature for a named B-Rep face."""

    face_id: str
    feature_name: str
    surface_type: str
    centroid_mm: tuple[float, float, float]
    normal: tuple[float, float, float]
    area_mm2: float


@dataclass(frozen=True)
class FrozenPrefixSnapshot:
    """Cached snapshot of all features up to and including the freeze bar."""

    freeze_after: str
    frozen_features: tuple[str, ...]
    prefix_sha256: str
    face_descriptors: tuple[FaceDescriptor, ...]


@dataclass(frozen=True)
class GhostReference:
    """Preserved ghost geometry for a missing reference needed by a downstream feature."""

    consumer_feature: str
    missing_face_id: str
    last_known: FaceDescriptor


@dataclass(frozen=True)
class ReattachCandidate:
    """Ranked active face candidate for re-attaching a broken reference."""

    candidate_face_id: str
    score: float
    centroid_distance_mm: float
    normal_angle_deg: float
    area_ratio_diff: float
    same_surface_type: bool


@dataclass(frozen=True)
class RebuildPlan:
    """Summary of which features skip rebuild (frozen) vs execute (active)."""

    frozen_skipped: tuple[str, ...]
    active_to_rebuild: tuple[str, ...]
    prefix_cache_hit: bool


class FreezeGhostingManager:
    """Manages freeze-bar prefix caching and missing-reference ghost recovery."""

    def __init__(self) -> None:
        self._snapshot: FrozenPrefixSnapshot | None = None
        self._last_known_faces: dict[str, FaceDescriptor] = {}
        self._ghosts: list[GhostReference] = []

    @property
    def snapshot(self) -> FrozenPrefixSnapshot | None:
        return self._snapshot

    @property
    def ghosts(self) -> tuple[GhostReference, ...]:
        return tuple(self._ghosts)

    def record_active_faces(self, descriptors: Sequence[FaceDescriptor]) -> None:
        """Persist latest valid face descriptors so ghosting can recall them if lost."""
        for d in descriptors:
            self._last_known_faces[d.face_id] = d

    @staticmethod
    def _hash_prefix(feature_names: Sequence[str], params_by_feature: dict[str, dict[str, Any]]) -> str:
        payload = {name: params_by_feature.get(name, {}) for name in feature_names}
        raw = json.dumps(payload, sort_keys=True, default=str).encode('utf-8')
        return hashlib.sha256(raw).hexdigest()

    def freeze(
        self,
        feature_order: Sequence[str],
        after_feature: str,
        params_by_feature: dict[str, dict[str, Any]],
        current_faces: Sequence[FaceDescriptor],
    ) -> FrozenPrefixSnapshot:
        """Park the freeze bar after ``after_feature`` and snapshot the prefix."""
        if after_feature not in feature_order:
            raise KeyError(f'Feature {after_feature!r} not in feature_order')
        idx = list(feature_order).index(after_feature)
        frozen = tuple(feature_order[: idx + 1])
        digest = self._hash_prefix(frozen, params_by_feature)
        self.record_active_faces(current_faces)
        frozen_set = set(frozen)
        snap_faces = tuple(f for f in current_faces if f.feature_name in frozen_set)
        self._snapshot = FrozenPrefixSnapshot(
            freeze_after=after_feature,
            frozen_features=frozen,
            prefix_sha256=digest,
            face_descriptors=snap_faces,
        )
        return self._snapshot

    def unfreeze(self) -> None:
        """Remove the freeze bar so all features rebuild normally."""
        self._snapshot = None

    def guard_edit(self, feature_name: str) -> None:
        """Refuse edits to any feature parked above or at the freeze bar."""
        if self._snapshot is not None and feature_name in self._snapshot.frozen_features:
            raise FrozenFeatureEditError(
                f'Feature {feature_name!r} is frozen (freeze bar after {self._snapshot.freeze_after!r}); '
                'unfreeze before editing.'
            )

    def plan_rebuild(
        self,
        feature_order: Sequence[str],
        params_by_feature: dict[str, dict[str, Any]],
    ) -> RebuildPlan:
        """Determine which features skip rebuild via frozen-prefix snapshot cache."""
        if self._snapshot is None:
            return RebuildPlan(
                frozen_skipped=(),
                active_to_rebuild=tuple(feature_order),
                prefix_cache_hit=False,
            )
        frozen = self._snapshot.frozen_features
        n_f = len(frozen)
        if tuple(feature_order[:n_f]) == frozen:
            cur_hash = self._hash_prefix(frozen, params_by_feature)
            if cur_hash == self._snapshot.prefix_sha256:
                return RebuildPlan(
                    frozen_skipped=frozen,
                    active_to_rebuild=tuple(feature_order[n_f:]),
                    prefix_cache_hit=True,
                )
        return RebuildPlan(
            frozen_skipped=(),
            active_to_rebuild=tuple(feature_order),
            prefix_cache_hit=False,
        )

    def audit_references(
        self,
        downstream_refs: dict[str, Sequence[str]],
        active_faces: Sequence[FaceDescriptor],
    ) -> tuple[GhostReference, ...]:
        """Detect missing face references and materialize ghost geometry from history."""
        active_ids = {f.face_id for f in active_faces}
        self.record_active_faces(active_faces)
        self._ghosts.clear()
        for consumer, ref_ids in downstream_refs.items():
            for rid in ref_ids:
                if rid not in active_ids and rid in self._last_known_faces:
                    self._ghosts.append(
                        GhostReference(
                            consumer_feature=consumer,
                            missing_face_id=rid,
                            last_known=self._last_known_faces[rid],
                        )
                    )
        return tuple(self._ghosts)

    def suggest_reattachments(
        self,
        ghost: GhostReference,
        active_faces: Sequence[FaceDescriptor],
        *,
        top_k: int = 3,
    ) -> tuple[ReattachCandidate, ...]:
        """Rank active faces by geometric similarity to ``ghost.last_known``."""
        ref = ghost.last_known
        scored: list[ReattachCandidate] = []
        for cand in active_faces:
            dx = cand.centroid_mm[0] - ref.centroid_mm[0]
            dy = cand.centroid_mm[1] - ref.centroid_mm[1]
            dz = cand.centroid_mm[2] - ref.centroid_mm[2]
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)

            dot = (
                cand.normal[0] * ref.normal[0]
                + cand.normal[1] * ref.normal[1]
                + cand.normal[2] * ref.normal[2]
            )
            dot_clamped = max(-1.0, min(1.0, dot))
            ang_deg = math.degrees(math.acos(dot_clamped))

            area_diff = abs(cand.area_mm2 - ref.area_mm2) / max(ref.area_mm2, 1e-6)
            same_type = cand.surface_type == ref.surface_type

            # Score in [0, 1]: higher is better
            s_dist = math.exp(-dist / 25.0)
            s_norm = max(0.0, 1.0 - ang_deg / 90.0)
            s_area = math.exp(-area_diff)
            s_type = 1.0 if same_type else 0.0
            score = 0.35 * s_dist + 0.30 * s_norm + 0.20 * s_area + 0.15 * s_type
            scored.append(
                ReattachCandidate(
                    candidate_face_id=cand.face_id,
                    score=score,
                    centroid_distance_mm=dist,
                    normal_angle_deg=ang_deg,
                    area_ratio_diff=area_diff,
                    same_surface_type=same_type,
                )
            )
        scored.sort(key=lambda c: c.score, reverse=True)
        return tuple(scored[: max(1, top_k)])
