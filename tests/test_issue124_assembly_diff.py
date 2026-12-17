"""Regression tests for Issue #124: Assembly kenforma diff detects modified instance source parts."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_BRACKET_TEMPLATE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="caliper_bracket",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def BracketSk(sk):
    sk.polyline([(0*mm, 0*mm), (90*mm, 0*mm), (90*mm, 45*mm), (0*mm, 45*mm)], name="outline")
    return sk

part.extrude(BracketSk, depth={thickness_mm}*mm, name="BracketBody")
"""

_ROTOR_TEMPLATE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="wilwood_rotor",
    units=UnitSystem("mm", "degree"),
    material=Material.steel(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def RotorSk(sk):
    c = sk.point(0*mm, 0*mm)
    sk.circle(c, {radius_mm}*mm)
    return sk

part.extrude(RotorSk, depth=28.0*mm, name="RotorDisc")
"""

_UPRIGHT_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="upright",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def UprightSk(sk):
    sk.polyline([(0*mm, 0*mm), (80*mm, 0*mm), (80*mm, 140*mm), (0*mm, 140*mm)], name="outline")
    return sk

part.extrude(UprightSk, depth=40.0*mm, name="UprightBody")
"""

_ASM_TEMPLATE = """\
# Classification: UNCONTROLLED
from pathlib import Path
from kenforma.assembly import Assembly
from kenforma.units import mm

_DIR = Path(__file__).resolve().parent
assembly = Assembly(name="corner_assembly")
up = assembly.insert(str(_DIR / "{upright_file}"), name="Upright")
brk = assembly.insert(str(_DIR / "{bracket_file}"), name="CaliperBracket")
rot = assembly.insert(str(_DIR / "{rotor_file}"), name="WilwoodRotor")
brk.set_pose(tx=10.0*mm, ty=20.0*mm, tz=0.0*mm)
rot.set_pose(tx=0.0*mm, ty=0.0*mm, tz=45.0*mm)
assembly.mate_fixed(up)
"""


def _run_cli_diff(rev_a: Path, rev_b: Path, *, as_json: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "kenforma.runner", "diff", str(rev_a), str(rev_b)]
    if as_json:
        cmd.append("--json")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"kenforma diff failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    return proc


def test_assembly_diff_detects_swapped_instance_source_paths(tmp_path: Path) -> None:
    (tmp_path / "Upright.kenforma").write_text(_UPRIGHT_SRC, encoding="utf-8")
    (tmp_path / "CaliperBracket_16.kenforma").write_text(_BRACKET_TEMPLATE.format(thickness_mm=16.0), encoding="utf-8")
    (tmp_path / "CaliperBracket_22.kenforma").write_text(_BRACKET_TEMPLATE.format(thickness_mm=22.0), encoding="utf-8")
    (tmp_path / "WilwoodRotor_305.kenforma").write_text(_ROTOR_TEMPLATE.format(radius_mm=152.5), encoding="utf-8")
    (tmp_path / "WilwoodRotor_330.kenforma").write_text(_ROTOR_TEMPLATE.format(radius_mm=165.0), encoding="utf-8")

    rev_a = tmp_path / "corner_revA.kenforma"
    rev_b = tmp_path / "corner_revB.kenforma"
    rev_a.write_text(
        _ASM_TEMPLATE.format(
            upright_file="Upright.kenforma",
            bracket_file="CaliperBracket_16.kenforma",
            rotor_file="WilwoodRotor_305.kenforma",
        ),
        encoding="utf-8",
    )
    rev_b.write_text(
        _ASM_TEMPLATE.format(
            upright_file="Upright.kenforma",
            bracket_file="CaliperBracket_22.kenforma",
            rotor_file="WilwoodRotor_330.kenforma",
        ),
        encoding="utf-8",
    )

    data = json.loads(_run_cli_diff(rev_a, rev_b, as_json=True).stdout)
    assert data["kind"] == "assembly"
    assert data["identical"] is False
    assert data["added_instances"] == []
    assert data["removed_instances"] == []
    assert data["moved_instances"] == []
    assert data["modified_instances"] == ["CaliperBracket", "WilwoodRotor"]

    text_out = _run_cli_diff(rev_a, rev_b, as_json=False).stdout
    assert "identical=False" in text_out
    assert "~2 modified instances" in text_out


def test_assembly_diff_detects_same_filename_modified_part_content(tmp_path: Path) -> None:
    dir_a = tmp_path / "revA"
    dir_b = tmp_path / "revB"
    dir_a.mkdir()
    dir_b.mkdir()

    for d, rotor_r in ((dir_a, 152.5), (dir_b, 165.0)):
        (d / "Upright.kenforma").write_text(_UPRIGHT_SRC, encoding="utf-8")
        (d / "CaliperBracket.kenforma").write_text(_BRACKET_TEMPLATE.format(thickness_mm=16.0), encoding="utf-8")
        (d / "WilwoodRotor.kenforma").write_text(_ROTOR_TEMPLATE.format(radius_mm=rotor_r), encoding="utf-8")
        (d / "corner.kenforma").write_text(
            _ASM_TEMPLATE.format(
                upright_file="Upright.kenforma",
                bracket_file="CaliperBracket.kenforma",
                rotor_file="WilwoodRotor.kenforma",
            ),
            encoding="utf-8",
        )

    data = json.loads(_run_cli_diff(dir_a / "corner.kenforma", dir_b / "corner.kenforma", as_json=True).stdout)
    assert data["kind"] == "assembly"
    assert data["identical"] is False
    assert data["modified_instances"] == ["WilwoodRotor"]
    assert data["moved_instances"] == []


def test_assembly_diff_identical_across_directories_reports_identical_true(tmp_path: Path) -> None:
    dir_a = tmp_path / "copyA"
    dir_b = tmp_path / "copyB"
    dir_a.mkdir()
    dir_b.mkdir()

    for d in (dir_a, dir_b):
        (d / "Upright.kenforma").write_text(_UPRIGHT_SRC, encoding="utf-8")
        (d / "CaliperBracket.kenforma").write_text(_BRACKET_TEMPLATE.format(thickness_mm=16.0), encoding="utf-8")
        (d / "WilwoodRotor.kenforma").write_text(_ROTOR_TEMPLATE.format(radius_mm=152.5), encoding="utf-8")
        (d / "corner.kenforma").write_text(
            _ASM_TEMPLATE.format(
                upright_file="Upright.kenforma",
                bracket_file="CaliperBracket.kenforma",
                rotor_file="WilwoodRotor.kenforma",
            ),
            encoding="utf-8",
        )

    data = json.loads(_run_cli_diff(dir_a / "corner.kenforma", dir_b / "corner.kenforma", as_json=True).stdout)
    assert data["kind"] == "assembly"
    assert data["identical"] is True
    assert data["modified_instances"] == []
    assert data["moved_instances"] == []
    assert data["added_instances"] == []
    assert data["removed_instances"] == []

    text_out = _run_cli_diff(dir_a / "corner.kenforma", dir_b / "corner.kenforma", as_json=False).stdout
    assert "identical=True" in text_out
    assert "~0 modified instances" in text_out
