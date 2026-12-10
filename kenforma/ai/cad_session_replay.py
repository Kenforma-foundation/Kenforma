"""Multi-Agent Collaborative CAD Session Replay & Determinism Verifier (Sprint 120).

Pure-Python deterministic event-sourced collaborative CAD edit log providing:
- Lamport logical clocks with canonical total ordering ``(lamport_ts, agent_id, event_id)``.
- Conflict-free replicated merge (LWW-Register for feature parameters and
  suppression flags, LWW-Element-Set for tags, total-ordered notes) across
  concurrent multi-agent branches.
- Canonical SHA-256 state-hash computation and multi-permutation replay
  determinism verifier proving identical model states regardless of delivery
  order or repeated execution.
- JSONL event-log serialization & parsing.

Zero LLM calls, zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


VALID_OPS = (
    "add_feature",
    "set_param",
    "suppress_feature",
    "unsuppress_feature",
    "add_tag",
    "remove_tag",
    "add_note",
)


@dataclass(frozen=True)
class CadEditEvent:
    event_id: str
    agent_id: str
    lamport_ts: int
    op: str
    target_id: str
    payload: Dict[str, Any] = field(default_factory=dict)

    def sort_key(self) -> Tuple[int, str, str]:
        return (int(self.lamport_ts), self.agent_id, self.event_id)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "agent_id": self.agent_id,
            "lamport_ts": int(self.lamport_ts),
            "op": self.op,
            "target_id": self.target_id,
            "payload": self.payload,
        }

    @staticmethod
    def from_dict(doc: Mapping[str, Any]) -> "CadEditEvent":
        return CadEditEvent(
            event_id=str(doc["event_id"]),
            agent_id=str(doc["agent_id"]),
            lamport_ts=int(doc["lamport_ts"]),
            op=str(doc["op"]),
            target_id=str(doc["target_id"]),
            payload=dict(doc.get("payload", {})),
        )


@dataclass(frozen=True)
class ReplayedFeatureState:
    feature_id: str
    kind: str
    params: Dict[str, Any]
    suppressed: bool
    tags: Tuple[str, ...]


@dataclass(frozen=True)
class ReplayStateResult:
    event_count: int
    unique_agents: Tuple[str, ...]
    max_lamport_ts: int
    features: Dict[str, ReplayedFeatureState]
    notes: Tuple[Tuple[str, str, str], ...]  # (target_id, agent_id, text)
    conflicts_resolved: int
    state_sha256: str
    log_sha256: str


@dataclass(frozen=True)
class DeterminismCheckReport:
    deterministic: bool
    runs_verified: int
    baseline_sha256: str
    observed_sha256s: Tuple[str, ...]
    event_count: int


class AgentSessionBranch:
    """Single-agent collaborative CAD edit recorder with a Lamport logical clock."""

    def __init__(self, agent_id: str, *, initial_clock: int = 0) -> None:
        if not agent_id.strip():
            raise ValueError("agent_id must be non-empty")
        self.agent_id = agent_id.strip()
        self.clock = int(initial_clock)
        self._counter = 0
        self._events: List[CadEditEvent] = []

    def sync_clock(self, remote_ts: int) -> int:
        self.clock = max(self.clock, int(remote_ts))
        return self.clock

    def record(self, op: str, target_id: str, payload: Optional[Mapping[str, Any]] = None) -> CadEditEvent:
        if op not in VALID_OPS:
            raise ValueError(f"Unsupported CAD edit op {op!r}; expected one of {VALID_OPS}")
        if not target_id.strip():
            raise ValueError("target_id must be non-empty")
        self.clock += 1
        self._counter += 1
        eid = f"{self.agent_id}:{self._counter:06d}"
        ev = CadEditEvent(eid, self.agent_id, self.clock, op, target_id.strip(), dict(payload or {}))
        self._events.append(ev)
        return ev

    @property
    def events(self) -> Tuple[CadEditEvent, ...]:
        return tuple(self._events)


def _event_sort_key(ev: CadEditEvent) -> Tuple[int, str, str]:
    return ev.sort_key()


def merge_session_logs(*logs: Sequence[CadEditEvent]) -> Tuple[CadEditEvent, ...]:
    """Merge multiple agent event logs into a deduplicated Lamport total order."""
    by_id: Dict[str, CadEditEvent] = {}
    for log in logs:
        for ev in log:
            if ev.op not in VALID_OPS:
                raise ValueError(f"Unsupported CAD edit op {ev.op!r}")
            existing = by_id.get(ev.event_id)
            if existing is not None and existing != ev:
                raise ValueError(f"Conflicting duplicate event_id {ev.event_id!r}")
            by_id[ev.event_id] = ev
    return tuple(sorted(by_id.values(), key=_event_sort_key))


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def replay_session(events: Sequence[CadEditEvent]) -> ReplayStateResult:
    """Replay events in canonical Lamport order with conflict-free LWW resolution."""
    ordered = merge_session_logs(events)
    kinds: Dict[str, str] = {}
    params: Dict[str, Dict[str, Tuple[Tuple[int, str, str], Any]]] = {}
    suppressed: Dict[str, Tuple[Tuple[int, str, str], bool]] = {}
    tags: Dict[str, Dict[str, Tuple[Tuple[int, str, str], bool]]] = {}
    notes: List[Tuple[str, str, str]] = []
    conflicts = 0

    for ev in ordered:
        tid = ev.target_id
        skey = ev.sort_key()
        if ev.op == "add_feature":
            kinds.setdefault(tid, str(ev.payload.get("kind", "generic")))
            params.setdefault(tid, {})
            tags.setdefault(tid, {})
            for pk, pv in dict(ev.payload.get("params", {})).items():
                prev = params[tid].get(pk)
                if prev is not None and prev[1] != pv:
                    conflicts += 1
                params[tid][pk] = (skey, pv)
        elif ev.op == "set_param":
            kinds.setdefault(tid, "generic")
            params.setdefault(tid, {})
            tags.setdefault(tid, {})
            pname = str(ev.payload["name"])
            pval = ev.payload["value"]
            prev = params[tid].get(pname)
            if prev is not None and prev[1] != pval:
                conflicts += 1
            params[tid][pname] = (skey, pval)
        elif ev.op in ("suppress_feature", "unsuppress_feature"):
            kinds.setdefault(tid, "generic")
            params.setdefault(tid, {})
            tags.setdefault(tid, {})
            flag = ev.op == "suppress_feature"
            prev_s = suppressed.get(tid)
            if prev_s is not None and prev_s[1] != flag:
                conflicts += 1
            suppressed[tid] = (skey, flag)
        elif ev.op in ("add_tag", "remove_tag"):
            kinds.setdefault(tid, "generic")
            params.setdefault(tid, {})
            tags.setdefault(tid, {})
            tname = str(ev.payload["tag"])
            tags[tid][tname] = (skey, ev.op == "add_tag")
        elif ev.op == "add_note":
            notes.append((tid, ev.agent_id, str(ev.payload.get("text", ""))))

    features_out: Dict[str, ReplayedFeatureState] = {}
    canonical_features: Dict[str, Any] = {}
    for fid in sorted(kinds.keys()):
        f_params = {k: v for k, (_, v) in sorted(params.get(fid, {}).items())}
        f_sup = suppressed[fid][1] if fid in suppressed else False
        f_tags = tuple(sorted(k for k, (_, active) in tags.get(fid, {}).items() if active))
        features_out[fid] = ReplayedFeatureState(fid, kinds[fid], f_params, f_sup, f_tags)
        canonical_features[fid] = {
            "kind": kinds[fid],
            "params": f_params,
            "suppressed": f_sup,
            "tags": list(f_tags),
        }

    state_sha = _canonical_sha256({"features": canonical_features, "notes": notes})
    log_sha = _canonical_sha256([e.to_dict() for e in ordered])
    agents = tuple(sorted({e.agent_id for e in ordered}))
    max_ts = max((e.lamport_ts for e in ordered), default=0)

    return ReplayStateResult(
        event_count=len(ordered),
        unique_agents=agents,
        max_lamport_ts=max_ts,
        features=features_out,
        notes=tuple(notes),
        conflicts_resolved=conflicts,
        state_sha256=state_sha,
        log_sha256=log_sha,
    )


def verify_replay_determinism(
    events: Sequence[CadEditEvent],
    *,
    n_shuffles: int = 5,
    seed: int = 42,
) -> DeterminismCheckReport:
    """Verify identical SHA-256 state hash across canonical + shuffled delivery orders."""
    if n_shuffles < 1:
        raise ValueError("n_shuffles must be >= 1")
    base = replay_session(events)
    rng = random.Random(seed)
    observed: List[str] = [base.state_sha256]
    buf = list(events)
    for _ in range(n_shuffles):
        rng.shuffle(buf)
        observed.append(replay_session(buf).state_sha256)
    all_equal = all(h == base.state_sha256 for h in observed)
    return DeterminismCheckReport(
        deterministic=all_equal,
        runs_verified=len(observed),
        baseline_sha256=base.state_sha256,
        observed_sha256s=tuple(observed),
        event_count=base.event_count,
    )


def serialize_events_jsonl(events: Sequence[CadEditEvent]) -> str:
    ordered = merge_session_logs(events)
    return "\n".join(json.dumps(e.to_dict(), sort_keys=True) for e in ordered) + ("\n" if ordered else "")


def parse_events_jsonl(jsonl_text: str) -> Tuple[CadEditEvent, ...]:
    out: List[CadEditEvent] = []
    for line in jsonl_text.splitlines():
        s = line.strip()
        if not s:
            continue
        out.append(CadEditEvent.from_dict(json.loads(s)))
    return tuple(out)
