"""Tests for OpenUSD (.usda) ASCII scene-graph exporter and parser."""

from __future__ import annotations

import pytest

from kenforma.export.usd_scene_export import (
    UsdMeshPrototype,
    UsdPreviewMaterial,
    UsdXformNode,
    export_usda_scene,
    parse_usda_scene,
)


def test_usda_export_and_roundtrip_with_instancing() -> None:
    mats = [
        UsdPreviewMaterial("Ti64", diffuse_rgb=(0.6, 0.62, 0.65), metallic=0.92, roughness=0.25),
        UsdPreviewMaterial("AnodizedBlue", diffuse_rgb=(0.15, 0.35, 0.75), metallic=0.8, roughness=0.3),
    ]
    protos = [
        UsdMeshPrototype(
            proto_id="HousingMesh",
            points_mm=((0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (0.0, 20.0, 0.0), (0.0, 0.0, 20.0)),
            face_vertex_counts=(3, 3, 3, 3),
            face_vertex_indices=(0, 2, 1, 0, 1, 3, 1, 2, 3, 2, 0, 3),
            material_name="AnodizedBlue",
        ),
        UsdMeshPrototype(
            proto_id="BoltMesh",
            points_mm=((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0)),
            face_vertex_counts=(3,),
            face_vertex_indices=(0, 1, 2),
            material_name="Ti64",
        ),
    ]
    tree = [
        UsdXformNode(
            name="PumpAssembly",
            children=(
                UsdXformNode("Housing", prototype_id="HousingMesh"),
                UsdXformNode("Bolt_1", translation_mm=(10.0, 0.0, 20.0), prototype_id="BoltMesh"),
                UsdXformNode("Bolt_2", translation_mm=(-10.0, 0.0, 20.0), prototype_id="BoltMesh"),
            ),
        )
    ]

    res = export_usda_scene(tree, protos, mats, default_prim="CryoPump", up_axis="Z")
    assert res.material_count == 2
    assert res.prototype_count == 2
    assert res.instance_count == 3
    assert res.xform_count == 5

    parsed = parse_usda_scene(res.usda_text)
    assert parsed.version == "1.0"
    assert parsed.up_axis == "Z"
    assert abs(parsed.meters_per_unit - 0.001) < 1e-12
    assert set(parsed.material_names) == {"Ti64", "AnodizedBlue"}
    assert set(parsed.mesh_names) == {"HousingMesh", "BoltMesh"}
    assert parsed.instanceable_count == 3


def test_usda_determinism_and_validation() -> None:
    mats = [UsdPreviewMaterial("Al")]
    protos = [UsdMeshPrototype("P1", ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), (3,), (0, 1, 2), "Al")]
    nodes = [UsdXformNode("N1", prototype_id="P1")]
    r1 = export_usda_scene(nodes, protos, mats)
    r2 = export_usda_scene(nodes, protos, mats)
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        export_usda_scene([], protos, mats)
    with pytest.raises(ValueError):
        parse_usda_scene("not a usda file")
