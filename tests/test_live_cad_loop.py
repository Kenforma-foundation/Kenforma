"""Tests for End-to-End Live CAD-Loop Agent Harness (Sprint 110 Track 1)."""

from __future__ import annotations

from pathlib import Path
import pytest

from kenforma.ai.live_cad_loop import CadLoopSpec, run_live_cad_loop


def test_live_cad_loop_pure_python_4_turns_pass(tmp_path: Path) -> None:
    report = run_live_cad_loop(tmp_path / "loop_plain", CadLoopSpec(part_name="MountBracket"), run_occ=False)
    assert report.occ_enabled is False
    assert report.all_passed is True
    assert len(report.turns) == 4
    assert [t.turn_name for t in report.turns] == [
        "mcp_jsonrpc",
        "feature_dag_and_tnp",
        "coupled_dfm_tol_plm_gate",
        "artifact_export",
    ]
    assert report.turns[0].metrics["tool_count"] >= 146
    assert report.turns[1].metrics["active_bindings"] >= 1
    assert Path(report.artifacts["kenforma"]).exists()
    assert Path(report.artifacts["svg"]).exists()
    assert len(report.canonical_sha256) == 64

    # Deterministic seal across identical runs
    rep2 = run_live_cad_loop(tmp_path / "loop_plain_2", CadLoopSpec(part_name="MountBracket"), run_occ=False)
    assert rep2.canonical_sha256 == report.canonical_sha256
    assert report.to_dict()["schema"] == "kenforma.live_cad_loop.v1"


@pytest.mark.occ
def test_live_cad_loop_with_occ_exports_step_and_auto_sheet(tmp_path: Path) -> None:
    report = run_live_cad_loop(tmp_path / "loop_occ", CadLoopSpec(part_name="AeroBracket"), run_occ=True)
    assert report.occ_enabled is True
    assert report.all_passed is True
    assert Path(report.artifacts["step"]).exists()
    assert Path(report.artifacts["svg"]).exists()
    assert report.turns[3].metrics["step_bytes"] > 200
