"""Tests for Multi-Agent Collaborative CAD Session Replay & Determinism Verifier."""

from __future__ import annotations

import pytest

from kenforma.ai.cad_session_replay import (
    AgentSessionBranch,
    merge_session_logs,
    parse_events_jsonl,
    replay_session,
    serialize_events_jsonl,
    verify_replay_determinism,
)


def test_multi_agent_lamport_merge_conflict_resolution_and_determinism() -> None:
    a1 = AgentSessionBranch("cad-architect")
    a2 = AgentSessionBranch("brep-invariants")

    # Agent 1 creates BasePad and sets depth=10
    e1 = a1.record("add_feature", "BasePad", {"kind": "extrude", "params": {"depth_mm": 10.0}})
    a1.record("add_tag", "BasePad", {"tag": "primary"})

    # Agent 2 syncs clock and concurrently edits depth=12 & adds Fillet
    a2.sync_clock(e1.lamport_ts)
    a2.record("set_param", "BasePad", {"name": "depth_mm", "value": 12.0})
    a2.record("add_feature", "EdgeFillet", {"kind": "fillet", "params": {"radius_mm": 2.0}})
    a2.record("add_note", "BasePad", {"text": "Increased depth for stiffness"})

    # Agent 1 also adds a concurrent edit at same Lamport ts=2 -> deterministic tie-break by agent_id
    a1.record("suppress_feature", "EdgeFillet")
    a2.record("unsuppress_feature", "EdgeFillet")

    merged = merge_session_logs(a1.events, a2.events)
    rep = replay_session(merged)
    assert rep.event_count == len(a1.events) + len(a2.events)
    assert rep.unique_agents == ("brep-invariants", "cad-architect")
    assert rep.features["BasePad"].params["depth_mm"] == 12.0
    assert rep.features["BasePad"].tags == ("primary",)
    assert rep.features["EdgeFillet"].suppressed is False  # unsuppress had higher Lamport ts (5 > 3)
    assert rep.conflicts_resolved >= 2
    assert len(rep.state_sha256) == 64

    # Determinism check across 8 shuffled delivery orders
    det = verify_replay_determinism(merged, n_shuffles=8, seed=123)
    assert det.deterministic is True
    assert det.runs_verified == 9
    assert all(h == rep.state_sha256 for h in det.observed_sha256s)

    # JSONL round-trip preserves exact state SHA-256
    jsonl = serialize_events_jsonl(merged)
    rep_rt = replay_session(parse_events_jsonl(jsonl))
    assert rep_rt.state_sha256 == rep.state_sha256


def test_validation_errors() -> None:
    b = AgentSessionBranch("agent-x")
    with pytest.raises(ValueError, match="Unsupported CAD edit op"):
        b.record("drop_database", "BasePad")
    with pytest.raises(ValueError, match="agent_id"):
        AgentSessionBranch("   ")
