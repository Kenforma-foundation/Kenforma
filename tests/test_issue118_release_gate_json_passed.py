"""Regression tests for Issue #118: release-gate --json sets passed=true for GO."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.runner import run_analyze_subcommand


_CLEAN_BLOCK_PART = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='clean_block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (80.0 * mm, 0.0 * mm), (80.0 * mm, 60.0 * mm), (0.0 * mm, 60.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(base, depth=30.0 * mm, name='Body')
"""


def test_release_gate_json_sets_passed_true_when_verdict_is_go(tmp_path: Path, capsys):
    """Issue #118: GO verdict with 0 failed checks must report passed=True in JSON & CLI."""
    part_path = tmp_path / "clean_block.kenforma"
    part_path.write_text(_CLEAN_BLOCK_PART, encoding="utf-8")

    rc = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="release-gate", use_occ=False, json=True, list_modes=False)
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "release-gate"
    assert payload["verdict"] == "GO"
    assert payload["passed"] is True
    assert payload["failed_checks"] == []
    assert payload["blockers"] == []
    assert payload["passed_checks"] == payload["checks"]

    # Human-readable output must also report passed=True
    rc_txt = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="release-gate", use_occ=False, json=False, list_modes=False)
    )
    assert rc_txt == 0
    assert "passed=True" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("verdict", "expected_passed"),
    [
        ("GO", True),
        ("PASS", True),
        ("NO-GO", False),
        ("HOLD", False),
        ("FAIL", False),
    ],
)
def test_release_gate_json_verdict_to_passed_mapping(
    tmp_path: Path, monkeypatch, capsys, verdict: str, expected_passed: bool
):
    """Verify passed is True iff verdict is GO or PASS and False for NO-GO/HOLD/FAIL."""
    from kenforma.part._part_convenience_api import PartConvenienceMixin

    part_path = tmp_path / "clean_block.kenforma"
    part_path.write_text(_CLEAN_BLOCK_PART, encoding="utf-8")

    class _FakeCheck:
        def __init__(self, ok: bool) -> None:
            self._ok = ok

        def to_dict(self) -> dict:
            return {"name": "mock_check", "passed": self._ok, "detail": verdict}

    def _fake_release_gate(self, *, use_occ: bool = False):
        return SimpleNamespace(
            stage="CDR",
            verdict=verdict,
            passed_checks=1 if expected_passed else 0,
            total_checks=1,
            checks=[_FakeCheck(expected_passed)],
            blockers=[] if expected_passed else ["mock blocker"],
            sha256_seal="0" * 64,
        )

    monkeypatch.setattr(PartConvenienceMixin, "release_gate", _fake_release_gate)
    rc = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="release-gate", use_occ=False, json=True, list_modes=False)
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["verdict"] == verdict
    assert payload["passed"] is expected_passed


@pytest.mark.occ
def test_release_gate_use_occ_json_sets_passed_true_when_go(tmp_path: Path, capsys):
    """Live OCC --use-occ release-gate --json reports passed=True whenever verdict=='GO'."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    part_path = tmp_path / "clean_block.kenforma"
    part_path.write_text(_CLEAN_BLOCK_PART, encoding="utf-8")

    rc = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="release-gate", use_occ=True, json=True, list_modes=False)
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["use_occ"] is True
    assert payload["verdict"] == "GO"
    assert payload["passed"] is True
    assert payload["failed_checks"] == []
