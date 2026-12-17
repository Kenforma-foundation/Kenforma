"""Regression tests for Issue #144: CLI analyze --mode rfq --use-occ live volume & cost_breaks."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.runner import run_analyze_subcommand


_MACHINED_UPRIGHT_PART = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='machined_upright',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def billet(sk):
    sk.polyline(
        [
            (-65.0 * mm, -145.0 * mm),
            (65.0 * mm, -145.0 * mm),
            (65.0 * mm, 145.0 * mm),
            (-65.0 * mm, 145.0 * mm),
        ],
        name='billet',
    )
    return sk

part.extrude(billet, depth=76.0 * mm, symmetric=True, name='Billet')

@part.sketch(part.XY_plane)
def hub_bore(sk):
    sk.circle(sk.point(0.0 * mm, 0.0 * mm), 45.0 * mm, name='bore')
    return sk

part.cut_extrude(hub_bore, depth=90.0 * mm, symmetric=True, name='HubBore')

@part.sketch(part.offset_plane(part.XY_plane, -38.0 * mm))
def lower_pocket(sk):
    sk.polyline(
        [
            (-50.0 * mm, -130.0 * mm),
            (50.0 * mm, -130.0 * mm),
            (50.0 * mm, -60.0 * mm),
            (-50.0 * mm, -60.0 * mm),
        ],
        name='lower_pkt',
    )
    return sk

part.cut_extrude(lower_pocket, depth=55.0 * mm, name='LowerPocket')

@part.sketch(part.offset_plane(part.XY_plane, -38.0 * mm))
def upper_pocket(sk):
    sk.polyline(
        [
            (-50.0 * mm, 60.0 * mm),
            (50.0 * mm, 60.0 * mm),
            (50.0 * mm, 130.0 * mm),
            (-50.0 * mm, 130.0 * mm),
        ],
        name='upper_pkt',
    )
    return sk

part.cut_extrude(upper_pocket, depth=55.0 * mm, name='UpperPocket')
"""


def test_rfq_cli_plain_emits_masses_and_cost_breaks(tmp_path: Path, capsys):
    """Plain (non-OCC) --mode rfq emits finished_mass_kg, billet_mass_kg, and cost_breaks."""
    part_path = tmp_path / "upright.kenforma"
    part_path.write_text(_MACHINED_UPRIGHT_PART, encoding="utf-8")

    rc = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="rfq", use_occ=False, json=True, list_modes=False)
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "rfq"
    assert payload["use_occ"] is False
    assert payload["finished_mass_kg"] > 0.0
    assert payload["billet_mass_kg"] > payload["finished_mass_kg"]
    assert payload["buy_to_fly_ratio"] > 1.0
    assert len(payload["cost_breaks"]) >= 4
    for br in payload["cost_breaks"]:
        assert br["quantity"] >= 1
        assert br["unit_total_usd"] > 0.0
        assert br["extended_total_usd"] >= br["unit_total_usd"]

    # Human-readable text output includes mass, buy_to_fly, and cost_breaks
    rc_txt = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="rfq", use_occ=False, json=False, list_modes=False)
    )
    assert rc_txt == 0
    out_txt = capsys.readouterr().out
    assert "passed=True" in out_txt
    assert "buy_to_fly=" in out_txt
    assert "cost_breaks:" in out_txt


@pytest.mark.occ
def test_rfq_cli_use_occ_computes_true_live_brep_buy_to_fly_ratio(tmp_path: Path, capsys):
    """Issue #144: --mode rfq --use-occ uses live OCC B-Rep volume (buy_to_fly > 1.25, not bbox ~1.09)."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    part_path = tmp_path / "upright.kenforma"
    part_path.write_text(_MACHINED_UPRIGHT_PART, encoding="utf-8")

    rc_plain = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="rfq", use_occ=False, json=True, list_modes=False)
    )
    assert rc_plain == 0
    plain = json.loads(capsys.readouterr().out)

    rc_occ = run_analyze_subcommand(
        SimpleNamespace(file=str(part_path), mode="rfq", use_occ=True, json=True, list_modes=False)
    )
    assert rc_occ == 0
    occ = json.loads(capsys.readouterr().out)

    assert occ["use_occ"] is True
    assert occ["buy_to_fly_ratio"] > 1.25
    assert occ["buy_to_fly_ratio"] > plain["buy_to_fly_ratio"] + 0.20
    assert occ["finished_mass_kg"] < plain["finished_mass_kg"] * 0.85
    assert occ["billet_mass_kg"] > occ["finished_mass_kg"]
    assert len(occ["cost_breaks"]) >= 4
    # Volume discount: qty=250 unit price must be strictly lower than qty=1
    assert occ["cost_breaks"][-1]["unit_total_usd"] < occ["cost_breaks"][0]["unit_total_usd"]
