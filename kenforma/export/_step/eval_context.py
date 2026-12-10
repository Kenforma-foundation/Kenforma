"""Typed evaluation context for modular STEP/B-Rep feature tree evaluation.

Holds active solid bodies, TNP history lineage, unit scaling, cooperative
cancellation tokens, structured warnings, and per-feature timing telemetry
without requiring OpenCASCADE at import time.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from typing import Any


class EvaluationCancelledError(RuntimeError):
    """Raised when an in-progress feature tree evaluation is cancelled."""


class CancellationToken:
    """Thread-safe cooperative cancellation token for long B-Rep builds."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._reason: str = ""

    def cancel(self, reason: str = "cancelled by caller") -> None:
        """Signal cancellation with an optional human-readable reason."""
        with self._lock:
            if not self._reason:
                self._reason = reason
            self._event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    def check_cancelled(self, stage: str = "") -> None:
        """Raise EvaluationCancelledError if cancellation has been requested."""
        if self._event.is_set():
            prefix = f"[{stage}] " if stage else ""
            raise EvaluationCancelledError(
                f"{prefix}Evaluation cancelled: {self.reason or 'requested'}"
            )


@dataclass(frozen=True)
class EvalWarning:
    """Structured non-fatal warning recorded during feature evaluation."""

    feature_name: str
    code: str
    message: str
    severity: str = "warning"

    def to_dict(self) -> dict[str, str]:
        return {
            "feature_name": self.feature_name,
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
        }


@dataclass(frozen=True)
class TnpHistoryEntry:
    """Immutable TNP topology transition record for a single feature step."""

    feature_name: str
    generated: dict[str, tuple[str, ...]] = field(default_factory=dict)
    modified: dict[str, tuple[str, ...]] = field(default_factory=dict)
    deleted: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature_name": self.feature_name,
            "generated": {k: list(v) for k, v in sorted(self.generated.items())},
            "modified": {k: list(v) for k, v in sorted(self.modified.items())},
            "deleted": list(self.deleted),
        }


@dataclass
class BodySlot:
    """Named solid body tracked inside an EvaluationContext."""

    body_id: str
    shape: Any
    feature_name: str
    volume_mm3: float = 0.0
    is_active: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def summary_dict(self) -> dict[str, Any]:
        return {
            "body_id": self.body_id,
            "feature_name": self.feature_name,
            "volume_mm3": round(float(self.volume_mm3), 6),
            "is_active": bool(self.is_active),
            "metadata": {k: self.metadata[k] for k in sorted(self.metadata)},
        }


@dataclass(frozen=True)
class TnpResolution:
    """Result of tracing an entity ID forward through TNP history."""

    source_id: str
    current_ids: tuple[str, ...]
    status: str  # "ACTIVE" | "MODIFIED" | "DELETED"
    last_feature: str | None


class EvaluationContext:
    """Central typed state passed between modular B-Rep feature evaluators."""

    def __init__(
        self,
        *,
        unit_scale_mm: float = 1000.0,
        cancellation: CancellationToken | None = None,
    ) -> None:
        if unit_scale_mm <= 0.0:
            raise ValueError(f"unit_scale_mm must be positive, got {unit_scale_mm}")
        self.unit_scale_mm: float = float(unit_scale_mm)
        self.cancellation: CancellationToken = cancellation or CancellationToken()
        self._bodies: dict[str, BodySlot] = {}
        self._primary_body_id: str | None = None
        self._tnp_history: list[TnpHistoryEntry] = []
        self._warnings: list[EvalWarning] = []
        self._timings_ms: dict[str, float] = {}

    # ── Unit conversion helpers ───────────────────────────────────────────

    def to_mm(self, value_si: float) -> float:
        """Convert a length in internal SI units (default meters) to mm."""
        return float(value_si) * self.unit_scale_mm

    def from_mm(self, value_mm: float) -> float:
        """Convert a length in mm to internal SI units."""
        return float(value_mm) / self.unit_scale_mm

    # ── Cancellation ──────────────────────────────────────────────────────

    def check_cancelled(self, stage: str = "") -> None:
        self.cancellation.check_cancelled(stage=stage)

    # ── Body management ───────────────────────────────────────────────────

    def register_body(
        self,
        body_id: str,
        shape: Any,
        *,
        feature_name: str,
        volume_mm3: float = 0.0,
        make_primary: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> BodySlot:
        """Register or replace a named solid body in the evaluation context."""
        if not body_id:
            raise ValueError("body_id must be a non-empty string")
        slot = BodySlot(
            body_id=body_id,
            shape=shape,
            feature_name=feature_name,
            volume_mm3=float(volume_mm3),
            is_active=True,
            metadata=dict(metadata) if metadata else {},
        )
        self._bodies[body_id] = slot
        if make_primary or self._primary_body_id is None:
            self._primary_body_id = body_id
        return slot

    def deactivate_body(self, body_id: str) -> None:
        """Mark a body inactive (e.g., consumed by a boolean or delete_body)."""
        if body_id not in self._bodies:
            raise KeyError(f"Unknown body_id {body_id!r}")
        self._bodies[body_id].is_active = False
        if self._primary_body_id == body_id:
            remaining = self.active_body_ids()
            self._primary_body_id = remaining[-1] if remaining else None

    def set_primary_body(self, body_id: str) -> None:
        slot = self._bodies.get(body_id)
        if slot is None or not slot.is_active:
            raise KeyError(f"Active body {body_id!r} not found")
        self._primary_body_id = body_id

    def get_body(self, body_id: str) -> BodySlot:
        if body_id not in self._bodies:
            raise KeyError(f"Unknown body_id {body_id!r}")
        return self._bodies[body_id]

    @property
    def primary_body(self) -> BodySlot | None:
        if self._primary_body_id is None:
            return None
        slot = self._bodies.get(self._primary_body_id)
        return slot if (slot is not None and slot.is_active) else None

    def active_body_ids(self) -> tuple[str, ...]:
        return tuple(
            bid for bid, slot in self._bodies.items() if slot.is_active
        )

    def active_bodies(self) -> tuple[BodySlot, ...]:
        return tuple(slot for slot in self._bodies.values() if slot.is_active)

    # ── TNP History Lineage ───────────────────────────────────────────────

    def record_tnp_history(
        self,
        feature_name: str,
        *,
        generated: dict[str, tuple[str, ...]] | None = None,
        modified: dict[str, tuple[str, ...]] | None = None,
        deleted: tuple[str, ...] = (),
    ) -> TnpHistoryEntry:
        entry = TnpHistoryEntry(
            feature_name=feature_name,
            generated=dict(generated) if generated else {},
            modified=dict(modified) if modified else {},
            deleted=tuple(deleted),
        )
        self._tnp_history.append(entry)
        return entry

    @property
    def tnp_history(self) -> tuple[TnpHistoryEntry, ...]:
        return tuple(self._tnp_history)

    def resolve_entity_id(self, entity_id: str) -> TnpResolution:
        """Trace an entity ID forward across recorded TNP history entries."""
        frontier: list[str] = [entity_id]
        was_modified = False
        last_feature: str | None = None

        for entry in self._tnp_history:
            next_frontier: list[str] = []
            touched = False
            deleted_set = set(entry.deleted)
            for eid in frontier:
                if eid in deleted_set:
                    touched = True
                    continue
                if eid in entry.modified:
                    touched = True
                    was_modified = True
                    for child in entry.modified[eid]:
                        if child not in next_frontier:
                            next_frontier.append(child)
                else:
                    if eid not in next_frontier:
                        next_frontier.append(eid)
            if touched:
                last_feature = entry.feature_name
            frontier = next_frontier
            if not frontier:
                return TnpResolution(
                    source_id=entity_id,
                    current_ids=(),
                    status="DELETED",
                    last_feature=last_feature,
                )

        status = "MODIFIED" if was_modified else "ACTIVE"
        return TnpResolution(
            source_id=entity_id,
            current_ids=tuple(frontier),
            status=status,
            last_feature=last_feature,
        )

    # ── Warnings & Timing Telemetry ───────────────────────────────────────

    def add_warning(
        self,
        feature_name: str,
        code: str,
        message: str,
        *,
        severity: str = "warning",
    ) -> EvalWarning:
        warn = EvalWarning(
            feature_name=feature_name,
            code=code,
            message=message,
            severity=severity,
        )
        self._warnings.append(warn)
        return warn

    @property
    def warnings(self) -> tuple[EvalWarning, ...]:
        return tuple(self._warnings)

    def record_timing(self, feature_name: str, elapsed_ms: float) -> None:
        self._timings_ms[feature_name] = float(elapsed_ms)

    @property
    def timings_ms(self) -> dict[str, float]:
        return dict(self._timings_ms)

    # ── Deterministic Snapshot Digest ─────────────────────────────────────

    def snapshot_digest(self) -> str:
        """Return a deterministic SHA-256 digest of context state (excluding timings)."""
        payload = {
            "unit_scale_mm": self.unit_scale_mm,
            "primary_body_id": self._primary_body_id,
            "bodies": [
                self._bodies[k].summary_dict() for k in sorted(self._bodies)
            ],
            "tnp_history": [e.to_dict() for e in self._tnp_history],
            "warnings": [w.to_dict() for w in self._warnings],
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = [
    "BodySlot",
    "CancellationToken",
    "EvalWarning",
    "EvaluationCancelledError",
    "EvaluationContext",
    "TnpHistoryEntry",
    "TnpResolution",
]
