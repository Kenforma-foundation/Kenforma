"""Regression tests for Issue #132: Nested subassembly BOM roll-up and Assembly.clashes()."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.units import mm

_PART_TEMPLATE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="{name}",
    units=UnitSystem("mm", "degree"),
    material=Material.{material_ctor}(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def BoxSk(sk):
    sk.polyline([(0*mm, 0*mm), ({w}*mm, 0*mm), ({w}*mm, {h}*mm), (0*mm, {h}*mm)], name="outline")
    return sk

part.extrude(BoxSk, depth={d}*mm, name="Body")
"""


def _write_nested_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    upright = tmp_path / "upright.kenforma"
    rotor = tmp_path / "rotor.kenforma"
    rail = tmp_path / "chassis_rail.kenforma"
    upright.write_text(_PART_TEMPLATE.format(name="upright", material_ctor="aluminum", w=40, h=40, d=20), encoding="utf-8")
    rotor.write_text(_PART_TEMPLATE.format(name="rotor", material_ctor="steel", w=30, h=30, d=15), encoding="utf-8")
    rail.write_text(_PART_TEMPLATE.format(name="chassis_rail", material_ctor="steel", w=100, h=20, d=20), encoding="utf-8")

    corner_sub = tmp_path / "corner_sub.kenforma"
    corner_sub.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import mm\n"
        "assembly = Assembly(name='corner_sub')\n"
        f"up = assembly.insert({str(upright)!r}, name='upright')\n"
        f"rot = assembly.insert({str(rotor)!r}, name='rotor')\n"
        "rot.set_pose(tx=60.0 * mm, ty=0.0 * mm, tz=0.0 * mm)\n"
        "assembly.mate_fixed(up)\n",
        encoding="utf-8",
    )

    vehicle_mixed = tmp_path / "vehicle_mixed.kenforma"
    vehicle_mixed.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import mm\n"
        "assembly = Assembly(name='vehicle_mixed')\n"
        f"r = assembly.insert({str(rail)!r}, name='main_rail')\n"
        "r.set_pose(tx=0.0 * mm, ty=100.0 * mm, tz=0.0 * mm)\n"
        f"s1 = assembly.insert_assembly({str(corner_sub)!r}, name='front_corner', flexible=False)\n"
        f"s2 = assembly.insert_assembly({str(corner_sub)!r}, name='rear_corner', flexible=True)\n"
        "s2.set_pose(tx=200.0 * mm, ty=0.0 * mm, tz=0.0 * mm)\n"
        "assembly.mate_fixed(r)\n",
        encoding="utf-8",
    )

    vehicle_pure_nested = tmp_path / "vehicle_pure_nested.kenforma"
    vehicle_pure_nested.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import mm\n"
        "assembly = Assembly(name='vehicle_pure_nested')\n"
        f"s1 = assembly.insert_assembly({str(corner_sub)!r}, name='front_left', flexible=False)\n"
        f"s2 = assembly.insert_assembly({str(corner_sub)!r}, name='front_right', flexible=True)\n"
        "s2.set_pose(tx=200.0 * mm, ty=0.0 * mm, tz=0.0 * mm)\n"
        f"s3 = assembly.insert_assembly({str(corner_sub)!r}, name='spare_suppressed', flexible=False)\n"
        "s3.suppressed = True\n",
        encoding="utf-8",
    )
    return corner_sub, vehicle_mixed, vehicle_pure_nested


def _run_bom_cli(asm_path: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "kenforma.runner", "analyze", str(asm_path), "--mode", "bom", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"analyze bom failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    return json.loads(proc.stdout)


def test_cli_bom_rolls_up_nested_rigid_and_flexible_subassemblies(tmp_path: Path) -> None:
    _corner, vehicle_mixed, _pure = _write_nested_fixture(tmp_path)
    bom = _run_bom_cli(vehicle_mixed)

    assert bom["kind"] == "assembly"
    assert bom["mode"] == "bom"
    assert bom["instance_count"] == 5
    assert bom["unique_parts"] == 3
    assert bom["total_mass_kg"] > 0.0
    assert bom["total_cost_usd"] > 0.0

    qty_by_part = {item["part_name"]: item["quantity"] for item in bom["items"]}
    assert qty_by_part == {"chassis_rail": 1, "rotor": 2, "upright": 2}


def test_cli_bom_pure_subassembly_root_and_suppressed_exclusion(tmp_path: Path) -> None:
    _corner, _mixed, vehicle_pure = _write_nested_fixture(tmp_path)
    bom = _run_bom_cli(vehicle_pure)

    assert bom["kind"] == "assembly"
    assert bom["instance_count"] == 4
    assert bom["unique_parts"] == 2
    assert bom["total_mass_kg"] > 0.0
    qty_by_part = {item["part_name"]: item["quantity"] for item in bom["items"]}
    assert qty_by_part == {"rotor": 2, "upright": 2}


@pytest.mark.occ
def test_nested_subassembly_clashes_detected_for_rigid_and_flexible(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    block = tmp_path / "block.kenforma"
    block.write_text(_PART_TEMPLATE.format(name="block", material_ctor="aluminum", w=40, h=40, d=20), encoding="utf-8")

    sub_file = tmp_path / "block_sub.kenforma"
    sub_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "assembly = Assembly(name='block_sub')\n"
        f"b = assembly.insert({str(block)!r}, name='blk')\n"
        "assembly.mate_fixed(b)\n",
        encoding="utf-8",
    )

    # 1. Clear separation between rigid & flexible subassemblies -> 0 clashes
    top_clear = Assembly(name="top_clear")
    top_clear.insert_assembly(str(sub_file), name="left", flexible=False)
    right_clear = top_clear.insert_assembly(str(sub_file), name="right", flexible=True)
    right_clear.set_pose(tx=80.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    assert top_clear.clashes() == []

    # 2. Overlapping rigid & flexible subassemblies (zero direct top-level instances!) -> clash detected
    top_clash = Assembly(name="top_clash")
    top_clash.insert_assembly(str(sub_file), name="left", flexible=False)
    right_clash = top_clash.insert_assembly(str(sub_file), name="right", flexible=True)
    right_clash.set_pose(tx=20.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    clashes = top_clash.clashes()
    assert len(clashes) == 1
    pair = tuple(sorted((clashes[0].a, clashes[0].b)))
    assert pair == ("left.blk", "right.blk")

    # 3. Direct top-level part overlapping a nested subassembly leaf -> clash detected
    top_mixed = Assembly(name="top_mixed")
    top_mixed.insert_assembly(str(sub_file), name="sub_a", flexible=False)
    direct = top_mixed.insert(str(block), name="direct_blk")
    direct.set_pose(tx=15.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    mixed_clashes = top_mixed.clashes()
    assert len(mixed_clashes) == 1
    mixed_pair = tuple(sorted((mixed_clashes[0].a, mixed_clashes[0].b)))
    assert mixed_pair == ("direct_blk", "sub_a.blk")
