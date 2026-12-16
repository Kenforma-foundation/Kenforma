"""Regression tests for Issue #100: kenforma diff hashes sketch geometry."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part.part_ir_serializer import (
    canonicalize_sketch_geometry,
    diff_part_ir,
    dumps_part_ir,
    loads_part_ir,
    serialize_part_to_ir,
)
from kenforma.units import UnitSystem, degree, mm

_HUB_TEMPLATE = """\
# Classification: UNCONTROLLED
import math
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

PCD_MM = {pcd_mm}
POCKET_DEPTH_MM = {pocket_depth_mm}

part = Part(
    name="cybercar_hub",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def HubBaseSk(sk):
    c = sk.point(0.0 * mm, 0.0 * mm)
    sk.circle(c, 80.0 * mm)
    return sk

part.extrude(HubBaseSk, depth=20.0 * mm, name="HubBase")

@part.sketch(part.plane_from_face("HubBase.top"))
def PocketSk(sk):
    c = sk.point(0.0 * mm, 0.0 * mm)
    sk.circle(c, 30.0 * mm)
    return sk

part.cut_extrude(PocketSk, depth=POCKET_DEPTH_MM * mm, name="Pocket")

for i in range(4):
    angle = i * (math.pi / 2.0)
    bx = (PCD_MM / 2.0) * math.cos(angle)
    by = (PCD_MM / 2.0) * math.sin(angle)

    def _make_bolt_sketch(sk, x=bx, y=by):
        c = sk.point(x * mm, y * mm)
        sk.circle(c, 6.0 * mm)
        return sk

    _make_bolt_sketch.__name__ = f"HubBoltSk_{{i}}"
    bolt_sk = part.sketch(part.plane_from_face("HubBase.top"))(_make_bolt_sketch)
    part.cut_extrude(bolt_sk, depth=20.0 * mm, name=f"HubBolt_{{i}}")
"""


def _run_cli_diff(rev_a: Path, rev_b: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "kenforma.runner", "diff", str(rev_a), str(rev_b), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"kenforma diff failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    return json.loads(proc.stdout)


def test_cli_diff_detects_pcd_hole_location_change(tmp_path: Path) -> None:
    rev_a = tmp_path / "revA.kenforma"
    rev_b = tmp_path / "revB.kenforma"
    rev_a.write_text(_HUB_TEMPLATE.format(pcd_mm=114.3, pocket_depth_mm=10.0), encoding="utf-8")
    rev_b.write_text(_HUB_TEMPLATE.format(pcd_mm=120.0, pocket_depth_mm=10.0), encoding="utf-8")

    delta = _run_cli_diff(rev_a, rev_b)
    assert delta["identical"] is False
    assert delta["sha256_a"] != delta["sha256_b"]
    assert delta["added_features"] == []
    assert delta["removed_features"] == []

    modified = set(delta["modified_features"])
    for idx in range(4):
        assert f"HubBoltSk_{idx}" in modified
        assert f"HubBolt_{idx}" in modified
    assert "HubBase" not in modified
    assert "Pocket" not in modified


def test_cli_diff_detects_both_pocket_depth_and_pcd_changes(tmp_path: Path) -> None:
    rev_a = tmp_path / "revA.kenforma"
    rev_b = tmp_path / "revB.kenforma"
    rev_a.write_text(_HUB_TEMPLATE.format(pcd_mm=114.3, pocket_depth_mm=10.0), encoding="utf-8")
    rev_b.write_text(_HUB_TEMPLATE.format(pcd_mm=120.0, pocket_depth_mm=14.0), encoding="utf-8")

    delta = _run_cli_diff(rev_a, rev_b)
    assert delta["identical"] is False
    modified = set(delta["modified_features"])
    assert "Pocket" in modified
    for idx in range(4):
        assert f"HubBoltSk_{idx}" in modified
        assert f"HubBolt_{idx}" in modified


def test_cli_diff_identical_parts_report_identical_true(tmp_path: Path) -> None:
    rev_a = tmp_path / "revA.kenforma"
    rev_b = tmp_path / "revA_copy.kenforma"
    src = _HUB_TEMPLATE.format(pcd_mm=114.3, pocket_depth_mm=10.0)
    rev_a.write_text(src, encoding="utf-8")
    rev_b.write_text(src, encoding="utf-8")

    delta = _run_cli_diff(rev_a, rev_b)
    assert delta["identical"] is True
    assert delta["sha256_a"] == delta["sha256_b"]
    assert delta["modified_features"] == []
    assert delta["added_features"] == []
    assert delta["removed_features"] == []


def _build_mixed_sketch_part(
    *,
    line_len_mm: float = 40.0,
    arc_sweep_deg: float = 90.0,
    poly_x_mm: float = 20.0,
) -> Part:
    part = Part(
        name="mixed_sketch_part",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def ProfileSk(sk):
        p0 = sk.point(0.0 * mm, 0.0 * mm)
        p1 = sk.point(line_len_mm * mm, 0.0 * mm)
        ln = sk.line(p0, p1)
        sk.arc(p0, 12.0 * mm, 0.0 * degree, arc_sweep_deg * degree)
        sk.polyline(
            [(0.0 * mm, 0.0 * mm), (poly_x_mm * mm, 0.0 * mm), (poly_x_mm * mm, 10.0 * mm)],
            name="outline",
        )
        sk.constrain(sk.length(ln) == line_len_mm * mm, sk.coincident(p0, sk.origin))
        return sk

    part.extrude(ProfileSk, depth=8.0 * mm, name="Boss")
    return part


def test_sketch_line_arc_polyline_and_constraint_edits_change_ir_hash() -> None:
    base = serialize_part_to_ir(_build_mixed_sketch_part())
    assert loads_part_ir(dumps_part_ir(base), verify_hash=True) == base

    line_edited = serialize_part_to_ir(_build_mixed_sketch_part(line_len_mm=45.0))
    arc_edited = serialize_part_to_ir(_build_mixed_sketch_part(arc_sweep_deg=120.0))
    poly_edited = serialize_part_to_ir(_build_mixed_sketch_part(poly_x_mm=25.0))

    for variant in (line_edited, arc_edited, poly_edited):
        delta = diff_part_ir(base, variant)
        assert delta["identical"] is False
        assert "ProfileSk" in delta["modified_features"]
        assert "Boss" in delta["modified_features"]


def test_canonicalize_sketch_geometry_has_no_memory_addresses() -> None:
    part = _build_mixed_sketch_part()
    sk = part.features[0].params["sketch"]
    payload = canonicalize_sketch_geometry(sk)
    raw = json.dumps(payload, sort_keys=True)
    assert "0x" not in raw
    assert payload["__sketch__"] == "ProfileSk"
    assert len(payload["entities"]) >= 5
    assert len(payload["constraints"]) == 2
    assert math.isclose(payload["entities"][1]["x_si"], 0.0)
