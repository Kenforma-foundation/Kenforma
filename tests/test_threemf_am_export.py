"""Tests for 3MF Core + Production + Beam-Lattice exporter and parser."""

from __future__ import annotations

import pytest

from kenforma.export.threemf_am_export import (
    BeamLatticeObject,
    ThreeMFBuildItem,
    ThreeMFMaterial,
    ThreeMFMeshObject,
    export_3mf_archive,
    parse_3mf_archive,
)


def test_3mf_mesh_and_beam_lattice_roundtrip() -> None:
    mesh = ThreeMFMeshObject(
        object_id=1,
        name="BracketSkin",
        vertices=((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (0.0, 0.0, 10.0)),
        triangles=((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)),
        material_index=0,
    )
    lattice = BeamLatticeObject(
        object_id=2,
        name="BCCCore",
        nodes=((0.0, 0.0, 0.0), (10.0, 10.0, 10.0), (5.0, 5.0, 5.0)),
        beams=((0, 2, 0.6, 0.5), (2, 1, 0.5, 0.6)),
        default_radius_mm=0.5,
        cap_mode="sphere",
    )
    items = [
        ThreeMFBuildItem(object_id=1, part_number="KF-BRK-01"),
        ThreeMFBuildItem(
            object_id=2,
            part_number="KF-LAT-02",
            transform_3x4=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 15.0, 0.0, 0.0),
        ),
    ]
    mats = [ThreeMFMaterial("Ti-6Al-4V", "#9BA3AEFF")]

    res = export_3mf_archive([mesh], items, materials=mats, beam_lattices=[lattice])
    assert res.object_count == 2
    assert res.total_triangles == 4
    assert res.total_beams == 2
    assert res.build_item_count == 2

    parsed = parse_3mf_archive(res.archive_bytes)
    assert parsed.unit == "millimeter"
    assert parsed.object_ids == (1, 2)
    assert parsed.total_vertices == 7
    assert parsed.total_triangles == 4
    assert parsed.total_beams == 2
    assert parsed.build_item_count == 2
    assert parsed.has_beam_lattice is True
    assert len(parsed.production_uuids) == 4


def test_3mf_determinism_and_validation() -> None:
    mesh = ThreeMFMeshObject(
        object_id=1,
        name="CubePart",
        vertices=((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        triangles=((0, 1, 2),),
    )
    items = [ThreeMFBuildItem(object_id=1)]
    r1 = export_3mf_archive([mesh], items)
    r2 = export_3mf_archive([mesh], items)
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        export_3mf_archive([], items)
    with pytest.raises(ValueError):
        ThreeMFBuildItem(object_id=1, transform_3x4=(1.0, 0.0))
    with pytest.raises(ValueError):
        BeamLatticeObject(1, "bad", ((0.0, 0.0, 0.0),), ((0, 0, 0.5, 0.5),), cap_mode="flat")
