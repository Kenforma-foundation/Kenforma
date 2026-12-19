"""Regression tests for Issue #192: Clear stale OCC-resolved undrawn notices & adaptive deflection."""

from __future__ import annotations

import math
import types
from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.ui.gl._occ_mesh_fallback import (
    _OCC_RESOLVABLE_KINDS,
    adaptive_viewport_deflection_mm,
    clear_viewport_occ_cache,
    collect_assembly_occ_fallback,
    filter_resolved_part_undrawn,
)


def _dummy_mesh_set() -> ImportedMeshSet:
    return ImportedMeshSet(
        meshes=[
            TessellationMesh(
                feature_name="stub",
                positions=[(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.0)],
                indices=[(0, 1, 2)],
                normals=[(0.0, 0.0, 1.0)],
                bbox_si=((0.0, 0.0, 0.0), (0.01, 0.01, 0.0)),
            )
        ]
    )


def test_occ_resolvable_kinds_include_chamfer_and_fillet() -> None:
    for kind in ("chamfer", "fillet"):
        assert kind in _OCC_RESOLVABLE_KINDS


def test_adaptive_viewport_deflection_mm_clamps_correctly() -> None:
    small = types.SimpleNamespace(bbox_si=lambda: ((0.0, 0.0, 0.0), (0.02, 0.02, 0.02)))
    medium = types.SimpleNamespace(bbox_si=lambda: ((0.0, 0.0, 0.0), (0.4, 0.3, 0.0)))
    large = types.SimpleNamespace(bbox_si=lambda: ((0.0, 0.0, 0.0), (2.0, 1.0, 1.0)))
    no_bbox = types.SimpleNamespace()

    # Small part (diag ~34.6 mm -> 0.086 mm) clamps to 0.4 mm floor
    assert math.isclose(adaptive_viewport_deflection_mm(small), 0.4)
    # Medium part (diag 500 mm -> 1.25 mm) scales linearly
    assert math.isclose(adaptive_viewport_deflection_mm(medium), 1.25)
    # Multi-metre assembly part (diag ~2449 mm -> 6.12 mm) clamps to 2.0 mm ceiling
    assert math.isclose(adaptive_viewport_deflection_mm(large), 2.0)
    # Missing bbox_si falls back cleanly
    assert math.isclose(adaptive_viewport_deflection_mm(no_bbox), 0.5)


def test_filter_resolved_part_undrawn_clears_chamfer_fillet_and_keeps_legacy_notices() -> None:
    part = types.SimpleNamespace(features=[])
    undrawn = [
        ("EdgeChamfer", "chamfer", "chamfer not supported in SDF"),
        ("TopRound", "fillet", "fillet not supported in SDF"),
        ("Transition", "loft", "loft not supported in SDF"),
        ("DatumSk", "extrude", "sketch on angled datum plane"),
        ("MixedSk", "extrude", "lines mixed with circles or arcs"),
    ]
    remaining = filter_resolved_part_undrawn(part, undrawn, _dummy_mesh_set())
    assert remaining == [
        ("Transition", "loft", "loft not supported in SDF"),
        ("DatumSk", "extrude", "sketch on angled datum plane"),
        ("MixedSk", "extrude", "lines mixed with circles or arcs"),
    ]


@pytest.mark.occ
def test_collect_assembly_occ_fallback_clears_chamfer_fillet_loft_and_preserves_datum(
    tmp_path: Path,
) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    clear_viewport_occ_cache()

    part_path = tmp_path / "filleted_part.kenforma"
    part_path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='hub', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def s(sk):\n"
        "    sk.polyline([(0*mm,0*mm),(40*mm,0*mm),(40*mm,40*mm),(0*mm,40*mm)], name='o')\n"
        "    return sk\n"
        "part.extrude(s, depth=20*mm, name='Body')\n"
        "part.fillet(part.named_face('Body.top'), radius=2.0*mm, name='TopRound')\n",
        encoding="utf-8",
    )

    asm = Assembly(name="hub_asm")
    asm.insert(str(part_path), name="front_hub")

    undrawn = [
        ("front_hub.TopRound", "fillet", "fillet not in SDF"),
        ("front_hub.EdgeChamfer", "chamfer", "chamfer not in SDF"),
        ("front_hub.NeckLoft", "loft", "loft not in SDF"),
        ("front_hub.CustomShell", "shell", "shell not in SDF"),
        ("front_hub.AngledRef", "extrude", "sketch on angled datum plane"),
    ]
    mesh_set, remaining = collect_assembly_occ_fallback(asm, undrawn)
    assert not mesh_set.is_empty()
    assert remaining == [
        ("front_hub.AngledRef", "extrude", "sketch on angled datum plane"),
    ]

    # When no preserved legacy notices exist, remaining is completely empty
    mesh_set_clean, remaining_clean = collect_assembly_occ_fallback(asm, undrawn[:4])
    assert not mesh_set_clean.is_empty()
    assert remaining_clean == []
