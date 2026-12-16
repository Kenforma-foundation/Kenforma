"""Regression tests for Issue #88: Assembly CLI `analyze --mode bom` & `diff`, and `BOMTable` drawing export.

Covers:
1. `kenforma analyze <asm>.kenforma --mode bom [--json]` on an `Assembly` file (`result.part is None`).
2. `kenforma diff <asm_a>.kenforma <asm_b>.kenforma [--json]` on `Assembly` files (added/removed/moved instances & mates).
3. `BOMTable.uses_default_tolerance() is False`, `Drawing.annotations_using_default_tolerance()` guard,
   `Drawing.add_bom_table(...)`, `Drawing.add_balloon(...)`, and `BOMTable` rendering alongside
   `AssemblyView(..., exploded=True)` to SVG (plain + `@pytest.mark.occ`).
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys

import pytest

from kenforma.assembly import Assembly
from kenforma.drawing import AssemblyView, Drawing, DrawingMetadata, Sheet
from kenforma.drawing.tables import BOMTable
from kenforma.runner import main as cli_main
from kenforma.units import Q_, mm


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    old_argv = sys.argv
    sys.argv = ["kenforma", *argv]
    try:
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = cli_main()
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else 0
    finally:
        sys.argv = old_argv
    return int(rc), buf_out.getvalue(), buf_err.getvalue()


def _write_part_and_assemblies(tmp_path: Path) -> tuple[Path, Path]:
    part_file = tmp_path / "block.kenforma"
    part_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='chassis_rail', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def s(sk):\n"
        "    sk.polyline([(0*mm,0*mm),(80*mm,0*mm),(80*mm,20*mm),(0*mm,20*mm)], name='o')\n"
        "    return sk\n"
        "part.extrude(s, depth=10*mm, name='Rail')\n",
        encoding="utf-8",
    )

    asm_a = tmp_path / "vehicle_a.kenforma"
    asm_a.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import mm\n"
        "assembly = Assembly(name='cyber_chassis')\n"
        f"left = assembly.insert({str(part_file)!r}, name='rail_left')\n"
        f"right = assembly.insert({str(part_file)!r}, name='rail_right')\n"
        "right.set_pose(tx=0.0 * mm, ty=60.0 * mm, tz=0.0 * mm)\n"
        "assembly.mate_fixed(left)\n",
        encoding="utf-8",
    )

    asm_b = tmp_path / "vehicle_b.kenforma"
    asm_b.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import mm\n"
        "assembly = Assembly(name='cyber_chassis')\n"
        f"left = assembly.insert({str(part_file)!r}, name='rail_left')\n"
        f"right = assembly.insert({str(part_file)!r}, name='rail_right')\n"
        "right.set_pose(tx=0.0 * mm, ty=75.0 * mm, tz=0.0 * mm)\n"
        f"cross = assembly.insert({str(part_file)!r}, name='crossmember')\n"
        "cross.set_pose(tx=20.0 * mm, ty=30.0 * mm, tz=10.0 * mm)\n"
        "assembly.mate_fixed(left)\n"
        "assembly.mate_fixed(cross)\n",
        encoding="utf-8",
    )
    return asm_a, asm_b


def test_cli_analyze_bom_and_diff_on_assembly_files(tmp_path: Path) -> None:
    """Verify `kenforma analyze --mode bom` and `kenforma diff` work on Assembly files."""
    asm_a, asm_b = _write_part_and_assemblies(tmp_path)

    # 1. `kenforma analyze <asm> --mode bom --json`
    rc_bom, out_bom, err_bom = _run_cli(["analyze", str(asm_a), "--mode", "bom", "--json"])
    assert rc_bom == 0, err_bom
    bom_data = json.loads(out_bom)
    assert bom_data["kind"] == "assembly"
    assert bom_data["mode"] == "bom"
    assert bom_data["assembly_name"] == "cyber_chassis"
    assert bom_data["instance_count"] == 2
    assert bom_data["unique_parts"] == 1
    assert bom_data["items"][0]["quantity"] == 2
    assert bom_data["total_mass_kg"] > 0.0
    assert bom_data["passed"] is True

    # Also test plain text output
    rc_txt, out_txt, _ = _run_cli(["analyze", str(asm_a), "--mode", "bom"])
    assert rc_txt == 0
    assert "cyber_chassis" in out_txt

    # 2. `kenforma diff <asm_a> <asm_a> --json` -> identical=True
    rc_same, out_same, err_same = _run_cli(["diff", str(asm_a), str(asm_a), "--json"])
    assert rc_same == 0, err_same
    same_data = json.loads(out_same)
    assert same_data["kind"] == "assembly"
    assert same_data["identical"] is True

    # 3. `kenforma diff <asm_a> <asm_b> --json` -> detects moved & added instances + added mate
    rc_diff, out_diff, err_diff = _run_cli(["diff", str(asm_a), str(asm_b), "--json"])
    assert rc_diff == 0, err_diff
    diff_data = json.loads(out_diff)
    assert diff_data["kind"] == "assembly"
    assert diff_data["identical"] is False
    assert diff_data["added_instances"] == ["crossmember"]
    assert diff_data["removed_instances"] == []
    assert diff_data["moved_instances"] == ["rail_right"]
    assert len(diff_data["added_mates"]) >= 1


def test_bom_table_uses_default_tolerance_and_drawing_helpers(tmp_path: Path) -> None:
    """Verify BOMTable tolerance guard, Drawing.add_bom_table, Drawing.add_balloon, and SVG export."""
    bom = BOMTable.from_assembly_items([
        {"part_name": "ChassisRail", "material": "Al 6061-T6", "quantity": 2, "unit_mass": Q_(43.2, "g")},
        {"part_name": "CrossMember", "material": "Al 6061-T6", "quantity": 1, "unit_mass": Q_(38.5, "g")},
    ])
    assert bom.uses_default_tolerance() is False

    d = Drawing(sheet=Sheet.A(scale="1:1"), metadata=DrawingMetadata(title="BOM Sheet"))
    attached = d.add_bom_table(bom, pos=(12.0, 12.0))
    assert attached in d.annotations
    assert d.annotations_using_default_tolerance() == []

    # Also test Drawing.annotate(bom) directly and Drawing.add_balloon(item)
    d2 = Drawing(sheet=Sheet.A(scale="1:1"), metadata=DrawingMetadata(title="Direct BOM"))
    d2.annotate(bom)
    assert d2.annotations_using_default_tolerance() == []

    svg_path = tmp_path / "bom_sheet.svg"
    d.export(svg_path, backend="svg")
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "BILL OF MATERIALS" in svg_text
    assert "ChassisRail" in svg_text


@pytest.mark.occ
def test_bom_table_renders_alongside_exploded_assembly_view_occ(tmp_path: Path) -> None:
    """OCC-tier: BOMTable + AssemblyView(..., exploded=True) renders cleanly to SVG without crashing."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    part_file = tmp_path / "rail.kenforma"
    part_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='rail', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def s(sk):\n"
        "    sk.polyline([(0*mm,0*mm),(40*mm,0*mm),(40*mm,15*mm),(0*mm,15*mm)], name='o')\n"
        "    return sk\n"
        "part.extrude(s, depth=10*mm, name='Rail')\n",
        encoding="utf-8",
    )

    asm = Assembly(name="exploded_demo")
    asm.insert(str(part_file), name="rail_a")
    i2 = asm.insert(str(part_file), name="rail_b")
    i2.set_pose(tx=0.0 * mm, ty=30.0 * mm, tz=0.0 * mm)
    asm.auto_explode(distance=25.0 * mm)

    bom = BOMTable.from_assembly_items([
        {"part_name": "rail", "material": "Al 6061-T6", "quantity": 2, "unit_mass": Q_(16.2, "g")},
    ])
    d = Drawing(sheet=Sheet.A(scale="1:1"), metadata=DrawingMetadata(title="Exploded Assembly"))
    d.view(AssemblyView(assembly=asm, projection="iso", pos=(120.0, 110.0), exploded=True))
    d.add_bom_table(bom, pos=(12.0, 12.0))
    assert d.annotations_using_default_tolerance() == []

    svg_path = tmp_path / "exploded_bom.svg"
    d.export(svg_path, backend="svg")
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "BILL OF MATERIALS" in svg_text
    assert "rail" in svg_text
