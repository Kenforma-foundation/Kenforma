"""Tests for hierarchical glTF 2.0 / GLB PBR assembly exporter."""

from __future__ import annotations

import pytest

from kenforma.export.gltf_pbr_assembly import (
    AssemblyNodeSpec,
    MeshPrimitiveSpec,
    PBRMaterialSpec,
    export_gltf_pbr_assembly,
    parse_glb_container,
)


def _unit_tetra_mesh(mesh_id: str, mat_name: str) -> MeshPrimitiveSpec:
    verts = (
        (0.0, 0.0, 0.0),
        (10.0, 0.0, 0.0),
        (0.0, 10.0, 0.0),
        (0.0, 0.0, 10.0),
    )
    indices = (0, 2, 1, 0, 1, 3, 1, 2, 3, 2, 0, 3)
    return MeshPrimitiveSpec(mesh_id=mesh_id, vertices=verts, indices=indices, material_name=mat_name)


def test_instanced_assembly_glb_roundtrip_and_explode_animation() -> None:
    mats = [
        PBRMaterialSpec("AnodizedAl", (0.75, 0.78, 0.82, 1.0), metallic_factor=0.9, roughness_factor=0.25),
        PBRMaterialSpec("TiBolt", (0.55, 0.56, 0.58, 1.0), metallic_factor=0.95, roughness_factor=0.20),
    ]
    meshes = [
        _unit_tetra_mesh("housing_mesh", "AnodizedAl"),
        _unit_tetra_mesh("bolt_mesh", "TiBolt"),
    ]
    nodes = [
        AssemblyNodeSpec("root_asm", children=("housing", "bolt_1", "bolt_2")),
        AssemblyNodeSpec("housing", mesh_id="housing_mesh"),
        AssemblyNodeSpec("bolt_1", mesh_id="bolt_mesh", translation=(5.0, 0.0, 10.0), explode_vector=(0.0, 0.0, 25.0)),
        AssemblyNodeSpec("bolt_2", mesh_id="bolt_mesh", translation=(-5.0, 0.0, 10.0), explode_vector=(0.0, 0.0, 25.0)),
    ]

    res = export_gltf_pbr_assembly(nodes, meshes, mats, scene_name="ValveAsm")
    assert res.node_count == 4
    assert res.mesh_count == 2
    assert res.material_count == 2
    assert res.animation_count == 1
    assert res.buffer_byte_length > 0

    doc, bin_chunk = parse_glb_container(res.glb_bytes)
    assert doc["asset"]["version"] == "2.0"
    assert len(doc["nodes"]) == 4
    assert len(doc["meshes"]) == 2
    # Both bolt nodes instance the same mesh index
    assert doc["nodes"][2]["mesh"] == doc["nodes"][3]["mesh"]
    assert len(doc["animations"][0]["channels"]) == 2
    assert len(bin_chunk) == res.buffer_byte_length


def test_deterministic_sha256_and_validation_errors() -> None:
    mats = [PBRMaterialSpec("Steel")]
    meshes = [_unit_tetra_mesh("m1", "Steel")]
    nodes = [AssemblyNodeSpec("n1", mesh_id="m1")]
    r1 = export_gltf_pbr_assembly(nodes, meshes, mats)
    r2 = export_gltf_pbr_assembly(nodes, meshes, mats)
    assert r1.sha256 == r2.sha256
    assert r1.animation_count == 0

    with pytest.raises(ValueError):
        export_gltf_pbr_assembly([], meshes, mats)
    with pytest.raises(ValueError):
        parse_glb_container(b"bad")
