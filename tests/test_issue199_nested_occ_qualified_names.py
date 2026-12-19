"""Regression tests for Issue #199: Qualified nested subassembly leaf names in OCC fallback & GLSL skip."""

from __future__ import annotations

import types
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.ui.gl._occ_mesh_fallback import (
    _iter_visible_assembly_leaves,
    clear_viewport_occ_cache,
    collect_assembly_occ_fallback,
)
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, mm


def _make_pure_sdf_box(name: str = "sdf_box") -> Part:
    part = Part(
        name=name,
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def sk(s):
        s.polyline([(0 * mm, 0 * mm), (30 * mm, 0 * mm), (30 * mm, 30 * mm), (0 * mm, 30 * mm)], name="o")
        return s

    part.extrude(sk, depth=15 * mm, name="Box")
    return part


def _make_occ_fallback_knuckle(name: str = "knuckle") -> Part:
    part = Part(
        name=name,
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.YZ_plane)
    def sk(s):
        s.circle(s.point(0 * mm, 0 * mm), 14 * mm)
        return s

    part.extrude(sk, depth=24 * mm, name="Boss")
    part.chamfer(part.named_face("Boss.top"), distance=1.5 * mm, name="TopChamfer")
    return part


def test_iter_visible_assembly_leaves_qualifies_unqualified_nested_leaves() -> None:
    knuckle = _make_occ_fallback_knuckle()
    box = _make_pure_sdf_box()
    # Simulate nested subassembly whose child instances carry UNQUALIFIED names
    leaf_occ = types.SimpleNamespace(
        name="IFSKnuckle_FA1_L", part=knuckle, transform=np.eye(4), suppressed=False, hidden=False, visible=True
    )
    leaf_sdf = types.SimpleNamespace(
        name="PlainBox_L", part=box, transform=np.eye(4), suppressed=False, hidden=False, visible=True
    )
    child_asm = types.SimpleNamespace(instances=[leaf_occ, leaf_sdf], subassemblies=[])
    sub_inst = types.SimpleNamespace(name="Suspension_6x4", assembly=child_asm, suppressed=False)
    master = types.SimpleNamespace(instances=[], subassemblies=[sub_inst])

    got = [(q, i.name) for q, i in _iter_visible_assembly_leaves(master)]
    assert got == [
        ("Suspension_6x4.IFSKnuckle_FA1_L", "IFSKnuckle_FA1_L"),
        ("Suspension_6x4.PlainBox_L", "PlainBox_L"),
    ]


@pytest.mark.occ
def test_nested_subassembly_clears_qualified_undrawn_and_skips_occ_sdf(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    clear_viewport_occ_cache()

    knuckle_part = _make_occ_fallback_knuckle("knuckle_v1.0")
    sdf_part = _make_pure_sdf_box("plain_box")

    # 1. Nested subassembly with UNQUALIFIED leaf names (exact Issue #199 condition)
    leaf_occ = types.SimpleNamespace(
        name="IFSKnuckle_FA1_L", part=knuckle_part, transform=np.eye(4), suppressed=False, hidden=False, visible=True
    )
    leaf_sdf = types.SimpleNamespace(
        name="PlainBox_L", part=sdf_part, transform=np.eye(4), suppressed=False, hidden=False, visible=True
    )
    child_asm = types.SimpleNamespace(instances=[leaf_occ, leaf_sdf], subassemblies=[])
    sub_inst = types.SimpleNamespace(name="Suspension_6x4", assembly=child_asm, suppressed=False)
    master = types.SimpleNamespace(name="cybercar_master", instances=[], subassemblies=[sub_inst])

    # Qualified undrawn rows emitted by GlslSdfCompiler
    undrawn = [
        ("Suspension_6x4.IFSKnuckle_FA1_L.Boss", "extrude", "off_xy"),
        ("Suspension_6x4.IFSKnuckle_FA1_L.TopChamfer", "chamfer", "chamfer not in SDF"),
    ]
    mesh_set, remaining = collect_assembly_occ_fallback(master, undrawn)
    assert len(mesh_set.meshes) == 1
    assert remaining == []
    # feature_name prefix before last '.' must equal exact qualified leaf name
    mesh_prefix = mesh_set.meshes[0].feature_name.rsplit(".", 1)[0]
    assert mesh_prefix == "Suspension_6x4.IFSKnuckle_FA1_L"

    # 2. GlslSdfCompiler.update_assembly with skip_sdf_instances={mesh_prefix}
    # must skip the OCC-resolved nested leaf while keeping the pure-SDF nested leaf
    compiler = GlslSdfCompiler(occ_fallback=False)
    glsl_all = compiler.update_assembly(master)
    glsl_skipped = compiler.update_assembly(
        master, skip_sdf_instances=frozenset({mesh_prefix}), force_rebuild=True
    )
    assert "sdf_partdef_0" in glsl_skipped
    assert len(glsl_skipped) < len(glsl_all)

    # 3. Also verify real Assembly.insert_assembly() end-to-end
    p_occ = tmp_path / "knuckle.kenforma"
    p_occ.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='knuckle', units=UnitSystem('mm','degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.YZ_plane)\n"
        "def s(sk):\n"
        "    sk.circle(sk.point(0*mm,0*mm), 12*mm)\n"
        "    return sk\n"
        "part.extrude(s, depth=20*mm, name='Boss')\n"
        "part.chamfer(part.named_face('Boss.top'), distance=1*mm, name='TopChamfer')\n",
        encoding="utf-8",
    )
    sub_file = tmp_path / "susp.kenforma"
    sub_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "assembly = Assembly(name='susp')\n"
        f"k = assembly.insert({str(p_occ)!r}, name='IFSKnuckle_FA1_L')\n"
        "assembly.mate_fixed(k)\n",
        encoding="utf-8",
    )
    top = Assembly(name="master")
    top.insert_assembly(str(sub_file), name="Suspension_6x4")
    c2 = GlslSdfCompiler(occ_fallback=False)
    c2.compile_assembly(top)
    ms2, rem2 = collect_assembly_occ_fallback(top, c2.last_undrawn)
    assert len(ms2.meshes) == 1
    assert rem2 == []
    assert ms2.meshes[0].feature_name.rsplit(".", 1)[0] == "Suspension_6x4.IFSKnuckle_FA1_L"
