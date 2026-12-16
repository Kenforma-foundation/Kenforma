"""Round 3 Dogfood: Routing, Electrical Harness, Weldment & Thermal/EMC."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly.spatial_hash_broadphase import (
    spatial_hash_broadphase,
    sweep_and_prune_broadphase,
)
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.routing.flexible_hose_catenary import FlexibleHoseSpec, solve_flexible_hose
from kenforma.routing.harness import AWG_PRESETS, HarnessSegment, HarnessWire
from kenforma.routing.nailboard import flatten_harness_to_nailboard
from kenforma.routing.pipe_spool_isometric import (
    PipeSpoolSegment,
    SpoolDesignSpec,
    generate_pipe_spool_isometric,
)
from kenforma.units import UnitSystem, mm


def _parse_strict_json(raw: str) -> dict:
    def _reject_const(token: str) -> None:
        raise ValueError(f"Non-RFC8259 JSON constant emitted: {token}")

    return json.loads(raw, parse_constant=_reject_const)


def _run_cli_analyze(part_path: Path, mode: str, *, use_occ: bool = True) -> dict:
    cmd = [sys.executable, "-m", "kenforma.runner", "analyze", str(part_path), "--mode", mode, "--json"]
    if use_occ:
        cmd.append("--use-occ")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"analyze {mode} failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    return _parse_strict_json(proc.stdout)


def test_dogfood_3a_brake_hose_and_pipe_spool_isometric() -> None:
    hose = solve_flexible_hose(
        FlexibleHoseSpec(
            hose_id="BRAKE_FL",
            start_mm=(0.0, 0.0, 200.0),
            end_mm=(320.0, 140.0, 110.0),
            start_tangent=(1.0, 0.0, -0.2),
            end_tangent=(0.8, 0.6, 0.0),
            hose_length_mm=430.0,
            outer_diam_mm=10.5,
            min_bend_radius_mm=38.0,
        )
    )
    assert math.isclose(hose.achieved_length_mm, 430.0, rel_tol=1e-3)
    assert hose.bend_radius_ok is True
    assert hose.min_bend_radius_mm >= 38.0
    assert hose.max_sag_mm > 0.0
    assert len(hose.centerline_mm) == 41

    iso = generate_pipe_spool_isometric(
        SpoolDesignSpec(
            spool_id="BRK-SP-01",
            line_number="HYD-FL-100",
            design_pressure_bar=140.0,
            fluid_service="DOT4_BRAKE",
        ),
        [
            PipeSpoolSegment("S1", (0.0, 0.0, 200.0), (150.0, 0.0, 200.0), nps='3/16"', schedule="0.7mm", material="CuNi 90/10"),
            PipeSpoolSegment("S2", (150.0, 0.0, 200.0), (150.0, 120.0, 200.0), nps='3/16"', schedule="0.7mm", material="CuNi 90/10"),
            PipeSpoolSegment("S3", (150.0, 120.0, 200.0), (150.0, 120.0, 110.0), nps='3/16"', schedule="0.7mm", material="CuNi 90/10", is_field_weld=True),
        ],
    )
    assert math.isclose(iso.total_pipe_length_mm, 360.0)
    assert math.isclose(iso.hydrotest_pressure_bar, 210.0)
    assert [w.weld_tag for w in iso.weld_balloons] == ["SW1", "SW2", "FW3"]
    root = ET.fromstring(iso.svg_text)
    assert root.tag.endswith("svg")


def test_dogfood_3a_hv_lv_harness_nailboard_flatten() -> None:
    segs = [
        HarnessSegment("TRUNK", [(0 * mm, 0 * mm, 0 * mm), (400 * mm, 0 * mm, 0 * mm)], conduit_inner_diameter=18.0 * mm),
        HarnessSegment("HV_BAT", [(400 * mm, 0 * mm, 0 * mm), (550 * mm, 180 * mm, 50 * mm)], conduit_inner_diameter=14.0 * mm),
        HarnessSegment("LV_ABS", [(400 * mm, 0 * mm, 0 * mm), (580 * mm, -150 * mm, -40 * mm)], conduit_inner_diameter=10.0 * mm),
    ]
    wires = [
        HarnessWire("W_HV_POS", AWG_PRESETS[10], ("TRUNK", "HV_BAT"), color="orange", signal_name="HV_400V_POS", current_a=28.0),
        HarnessWire("W_ABS_FL", AWG_PRESETS[20], ("TRUNK", "LV_ABS"), color="blue", signal_name="ABS_FL_SIG", current_a=0.5),
    ]
    layout = flatten_harness_to_nailboard(segs, wires)
    assert len(layout.branches) == 3
    assert len(layout.cut_list) == 2
    for branch in layout.branches:
        dx = branch.end_xy_mm[0] - branch.start_xy_mm[0]
        dy = branch.end_xy_mm[1] - branch.start_xy_mm[1]
        assert math.isclose(math.hypot(dx, dy), branch.true_length_mm, rel_tol=1e-4)
    svg_root = ET.fromstring(layout.to_svg())
    assert svg_root.tag.endswith("svg")


def test_dogfood_3a_broadphase_clash_against_moving_suspension_arm() -> None:
    hose = solve_flexible_hose(
        FlexibleHoseSpec(
            hose_id="BRAKE_FL",
            start_mm=(0.0, 0.0, 200.0),
            end_mm=(320.0, 140.0, 110.0),
            start_tangent=(1.0, 0.0, -0.2),
            end_tangent=(0.8, 0.6, 0.0),
            hose_length_mm=430.0,
        )
    )
    pts = np.asarray(hose.centerline_mm, dtype=np.float32)
    r = 6.0
    hose_min = [np.minimum(pts[i], pts[i + 1]) - r for i in range(len(pts) - 1)]
    hose_max = [np.maximum(pts[i], pts[i + 1]) + r for i in range(len(pts) - 1)]
    arm_idx = len(hose_min)

    # Clear rebound pose: 450 mm arm well below the hose -> 0 arm clashes
    clear_min = np.vstack(hose_min + [np.array([-50.0, -50.0, -180.0], dtype=np.float32)])
    clear_max = np.vstack(hose_max + [np.array([400.0, 100.0, -100.0], dtype=np.float32)])
    sh_clear = spatial_hash_broadphase(clear_min, clear_max)
    sap_clear = sweep_and_prune_broadphase(clear_min, clear_max)
    assert {tuple(p) for p in sh_clear.pairs} == {tuple(p) for p in sap_clear.pairs}
    assert not any(arm_idx in p for p in sh_clear.pairs)

    # Jounce clash pose: 450 mm diagonal arm sweeps directly through hose outer span
    hit = pts[-3]
    clash_min = np.vstack(hose_min + [np.array([hit[0] - 420.0, hit[1] - 120.0, hit[2] - 80.0], dtype=np.float32)])
    clash_max = np.vstack(hose_max + [np.array([hit[0] + 15.0, hit[1] + 15.0, hit[2] + 15.0], dtype=np.float32)])
    sh_clash = spatial_hash_broadphase(clash_min, clash_max)
    sap_clash = sweep_and_prune_broadphase(clash_min, clash_max)
    sh_set = {tuple(p) for p in sh_clash.pairs}
    sap_set = {tuple(p) for p in sap_clash.pairs}
    assert sh_set == sap_set
    assert any(arm_idx in p for p in sh_set)


def test_dogfood_3b_material_mapping_plain() -> None:
    def _make_plate(mat: Material) -> Part:
        p = Part(name="plate", units=UnitSystem("mm", "degree"), material=mat, registry=ColorRegistry())

        @p.sketch(p.XY_plane)
        def sk(s):
            s.polyline([(0 * mm, 0 * mm), (200 * mm, 0 * mm), (200 * mm, 120 * mm), (0 * mm, 120 * mm)], name="p")
            return s

        p.extrude(sk, depth=8.0 * mm, name="Plate")
        return p

    al_part = _make_plate(Material.aluminum())
    st_part = _make_plate(Material.steel())

    assert al_part.analyze("weld_distortion", use_occ=False).material_name == "Al-6061"
    assert st_part.analyze("weld_distortion", use_occ=False).material_name == "Steel-A36"
    assert al_part.analyze("emc", use_occ=False).material_name == "Al-6061"
    assert st_part.analyze("emc", use_occ=False).material_name == "Steel-CRS"
    assert st_part.analyze("conjugate_ht", use_occ=False).r_cond_k_w > al_part.analyze("conjugate_ht", use_occ=False).r_cond_k_w


_COLDPLATE_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="battery_coldplate_enclosure",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def PlateSk(sk):
    sk.polyline([(0*mm, 0*mm), (240*mm, 0*mm), (240*mm, 160*mm), (0*mm, 160*mm)], name="plate")
    return sk

part.extrude(PlateSk, depth=14.0*mm, name="ColdPlate")

for i, cy in enumerate((40.0, 80.0, 120.0)):
    def _ch(sk, y=cy):
        c = sk.point(y*mm, 7.0*mm)
        sk.circle(c, 3.0*mm)
        return sk
    _ch.__name__ = f"CoolChSk_{i}"
    ch_sk = part.sketch(part.YZ_plane)(_ch)
    part.cut_extrude(ch_sk, depth=240.0*mm, name=f"CoolCh_{i}")

@part.sketch(part.plane_from_face("ColdPlate.top"))
def VentSlotSk(sk):
    sk.polyline([(-15*mm, -2*mm), (15*mm, -2*mm), (15*mm, 2*mm), (-15*mm, 2*mm)], name="slot")
    return sk

part.cut_extrude(VentSlotSk, depth=14.0*mm, direction="-Z", name="VentSlot")
"""

_STEEL_PANEL_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="steel_enclosure_panel",
    units=UnitSystem("mm", "degree"),
    material=Material.steel(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def PanelSk(sk):
    sk.polyline([(0*mm, 0*mm), (300*mm, 0*mm), (300*mm, 200*mm), (0*mm, 200*mm)], name="panel")
    return sk

part.extrude(PanelSk, depth=2.5*mm, name="Panel")
"""


@pytest.mark.occ
def test_dogfood_3b_occ_coldplate_cli_and_part_analyze(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    cp_path = tmp_path / "coldplate.kenforma"
    cp_path.write_text(_COLDPLATE_SRC, encoding="utf-8")

    weld = _run_cli_analyze(cp_path, "weld_distortion", use_occ=True)
    assert weld["material_name"] == "Al-6061"
    assert math.isclose(weld["plate_thickness_mm"], 14.0, abs_tol=1e-2)
    assert weld["angular_distortion_deg"] > 0.0

    cht = _run_cli_analyze(cp_path, "conjugate_ht", use_occ=True)
    assert cht["channel_count"] == 3
    assert math.isclose(cht["channel_diameter_mm"], 6.0, abs_tol=1e-2)
    assert math.isclose(cht["channel_length_mm"], 240.0, abs_tol=1e-2)
    assert cht["outlet_temp_c"] > 25.0
    assert cht["max_surface_temp_c"] > cht["outlet_temp_c"]

    emc = _run_cli_analyze(cp_path, "emc", use_occ=True)
    assert emc["material_name"] == "Al-6061"
    # 1 top vent slot (30mm) + 6 cooling-channel openings on +-X walls (6mm)
    assert emc["aperture_count"] == 7
    assert math.isclose(emc["max_slot_length_mm"], 30.0, abs_tol=1e-2)
    assert math.isclose(emc["first_slot_resonance_ghz"], 5.0, abs_tol=0.05)


@pytest.mark.occ
def test_dogfood_3b_occ_steel_enclosure_strict_json(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    st_path = tmp_path / "steel_panel.kenforma"
    st_path.write_text(_STEEL_PANEL_SRC, encoding="utf-8")

    emc = _run_cli_analyze(st_path, "emc", use_occ=True)
    assert emc["material_name"] == "Steel-CRS"
    assert emc["aperture_count"] == 0
    assert emc["first_slot_resonance_ghz"] is None
    assert emc["passed_target"] is True

    weld = _run_cli_analyze(st_path, "weld_distortion", use_occ=True)
    assert weld["material_name"] == "Steel-A36"
    assert math.isclose(weld["plate_thickness_mm"], 2.5, abs_tol=1e-2)
