"""Regression tests for Issue #109: Live-OCC conjugate_ht channel selection & EMC all-wall apertures."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.physics.coupled_conjugate_ht_brep import select_fluid_channel_group
from kenforma.routing.coupled_enclosure_emc_brep import analyze_brep_enclosure_emc


def _parse_strict_json(raw: str) -> dict:
    def _reject(token: str) -> None:
        raise ValueError(f"Non-RFC8259 JSON constant: {token}")

    return json.loads(raw, parse_constant=_reject)


def _run_cli_analyze(part_path: Path, mode: str) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "kenforma.runner", "analyze", str(part_path), "--mode", mode, "--use-occ", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"analyze {mode} failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    return _parse_strict_json(proc.stdout)


def test_select_fluid_channel_group_prefers_long_parallel_channels() -> None:
    bores = [
        ((1.0, 0.0, 0.0), 10.0, 360.0),
        ((1.0, 0.0, 0.0), 10.0, 360.0),
        ((1.0, 0.0, 0.0), 10.0, 360.0),
        ((1.0, 0.0, 0.0), 10.0, 360.0),
        ((1.0, 0.0, 0.0), 10.0, 360.0),
        ((1.0, 0.0, 0.0), 10.0, 360.0),
        ((0.0, 0.0, 1.0), 8.4, 28.0),
        ((0.0, 0.0, 1.0), 8.4, 28.0),
        ((0.0, 0.0, 1.0), 8.4, 28.0),
        ((0.0, 0.0, 1.0), 8.4, 28.0),
    ]
    n_ch, avg_d, avg_l = select_fluid_channel_group(bores)
    assert n_ch == 6
    assert math.isclose(avg_d, 10.0)
    assert math.isclose(avg_l, 360.0)

    # Y-axis channels also beat Z-axis mounting bores
    y_bores = [
        ((0.0, 1.0, 0.0), 8.0, 220.0),
        ((0.0, 1.0, 0.0), 8.0, 220.0),
        ((0.0, 0.0, 1.0), 6.5, 20.0),
        ((0.0, 0.0, 1.0), 6.5, 20.0),
    ]
    n_y, d_y, l_y = select_fluid_channel_group(y_bores)
    assert (n_y, d_y, l_y) == (2, 8.0, 220.0)


_ISSUE109_COLDPLATE_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="battery_coldplate_360x240x28",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def PlateSk(sk):
    sk.polyline([(0*mm, 0*mm), (360*mm, 0*mm), (360*mm, 240*mm), (0*mm, 240*mm)], name="plate")
    return sk

part.extrude(PlateSk, depth=28.0*mm, name="ColdPlate")

# 6 parallel phi-10 mm x 360 mm X-axis coolant channels (YZ_plane)
for i in range(6):
    cy = 35.0 + i * 34.0
    def _ch(sk, y=cy):
        c = sk.point(y*mm, 14.0*mm)
        sk.circle(c, 5.0*mm)
        return sk
    _ch.__name__ = f"CoolChSk_{i}"
    ch_sk = part.sketch(part.YZ_plane)(_ch)
    part.cut_extrude(ch_sk, depth=360.0*mm, name=f"CoolCh_{i}")

# 4 x phi-8.4 mm x 28 mm M8 corner mounting holes (Z-axis)
for idx, (bx, by) in enumerate(((20.0, 20.0), (340.0, 20.0), (340.0, 220.0), (20.0, 220.0))):
    def _bolt(sk, x=bx, y=by):
        c = sk.point(x*mm, y*mm)
        sk.circle(c, 4.2*mm)
        return sk
    _bolt.__name__ = f"MountBoltSk_{idx}"
    b_sk = part.sketch(part.XY_plane)(_bolt)
    part.cut_extrude(b_sk, depth=28.0*mm, name=f"MountBolt_{idx}")
"""


@pytest.mark.occ
def test_issue109_conjugate_ht_coldplate_prefers_6_x_channels_over_4_m8_bolts(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    cp_path = tmp_path / "coldplate_i109.kenforma"
    cp_path.write_text(_ISSUE109_COLDPLATE_SRC, encoding="utf-8")

    cht = _run_cli_analyze(cp_path, "conjugate_ht")
    assert cht["channel_count"] == 6
    assert math.isclose(cht["channel_diameter_mm"], 10.0, abs_tol=1e-2)
    assert math.isclose(cht["channel_length_mm"], 360.0, abs_tol=1e-1)
    assert math.isclose(cht["conduction_thickness_mm"], 9.0, abs_tol=1e-2)
    assert cht["outlet_temp_c"] > 25.0
    assert cht["max_surface_temp_c"] > cht["outlet_temp_c"]


_ISSUE109_FARADAY_BOX_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="faraday_box_280x200x110",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def OuterSk(sk):
    sk.polyline([(0*mm, 0*mm), (280*mm, 0*mm), (280*mm, 200*mm), (0*mm, 200*mm)], name="outer")
    return sk

part.extrude(OuterSk, depth=110.0*mm, name="OuterBox")

# Hollow interior cavity: 272 x 192 x 102 mm (4.0 mm wall thickness on all 6 sides)
@part.sketch(part.offset_plane(part.XY_plane, 4.0*mm))
def CavitySk(sk):
    sk.polyline([(4*mm, 4*mm), (276*mm, 4*mm), (276*mm, 196*mm), (4*mm, 196*mm)], name="cavity")
    return sk

part.cut_extrude(CavitySk, depth=102.0*mm, direction="+Z", name="Cavity")

# 3 through-wall cable apertures on -X end wall: phi-24 mm + 2x phi-10 mm
for idx, (cy, cz, rad) in enumerate(((100.0, 55.0, 12.0), (50.0, 55.0, 5.0), (150.0, 55.0, 5.0))):
    def _ap(sk, y=cy, z=cz, r=rad):
        c = sk.point(y*mm, z*mm)
        sk.circle(c, r*mm)
        return sk
    _ap.__name__ = f"CablePortSk_{idx}"
    ap_sk = part.sketch(part.YZ_plane)(_ap)
    part.cut_extrude(ap_sk, depth=10.0*mm, name=f"CablePort_{idx}")
"""


@pytest.mark.occ
def test_issue109_emc_hollowed_faraday_box_end_wall_apertures_and_wall_thickness(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    box_path = tmp_path / "faraday_box.kenforma"
    box_path.write_text(_ISSUE109_FARADAY_BOX_SRC, encoding="utf-8")

    emc = _run_cli_analyze(box_path, "emc")
    assert emc["material_name"] == "Al-6061"
    assert math.isclose(emc["wall_thickness_mm"], 4.0, abs_tol=1e-2)
    assert emc["aperture_count"] == 3
    assert math.isclose(emc["max_slot_length_mm"], 24.0, abs_tol=0.1)
    assert math.isclose(emc["first_slot_resonance_ghz"], 6.2457, abs_tol=0.05)


@pytest.mark.occ
def test_issue109_emc_unslotted_hollowed_box_wall_thickness_and_null_resonance() -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    outer = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(280.0, 200.0, 110.0)).Shape()
    inner = BRepPrimAPI_MakeBox(gp_Pnt(4.0, 4.0, 4.0), gp_Pnt(276.0, 196.0, 106.0)).Shape()
    hollow = BRepAlgoAPI_Cut(outer, inner).Shape()

    rep = analyze_brep_enclosure_emc(hollow, frequency_mhz=1000.0, target_se_db=40.0)
    assert math.isclose(rep.wall_thickness_mm, 4.0, abs_tol=1e-2)
    assert rep.aperture_count == 0
    assert math.isinf(rep.first_slot_resonance_ghz)
    assert rep.passed_target is True
