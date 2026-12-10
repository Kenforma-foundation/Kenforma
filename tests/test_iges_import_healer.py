"""Tests for kenforma.geometry.iges_import_healer."""

from __future__ import annotations

import pytest

from kenforma.geometry.iges_import_healer import (
    IgesHealOptions,
    classify_semantic_face_name,
    import_and_heal_iges,
    inspect_iges_text,
    write_occ_shape_to_iges,
)


def _iges_line(body: str, sec: str, seq: int) -> str:
    return f"{body:<72}{sec}{seq:7d}"


def test_inspect_iges_text_and_semantic_face_naming() -> None:
    sample = "\n".join(
        [
            _iges_line("Kenforma IGES test header", "S", 1),
            _iges_line("1H,,1H;,6Hsample;", "G", 1),
            _iges_line("     144       1", "D", 1),
            _iges_line("     144       0", "D", 2),
            _iges_line("     128       2", "D", 3),
            _iges_line("     128       0", "D", 4),
            _iges_line("     110       3", "D", 5),
            _iges_line("     110       0", "D", 6),
            _iges_line("144,1,0,0,0;", "P", 1),
            _iges_line("S      1G      1D      6P      1", "T", 1),
        ]
    )
    summary = inspect_iges_text(sample)
    assert summary.start_lines == 1
    assert summary.global_lines == 1
    assert summary.directory_entries == 3
    assert summary.trimmed_surface_count == 1
    assert summary.bspline_surface_count == 1
    assert summary.curve_entity_count == 1

    used: set[str] = set()
    assert classify_semantic_face_name("Part", "plane", (0.0, 0.0, 1.0), 1, used_names=used) == "Part.top"
    assert classify_semantic_face_name("Part", "plane", (0.0, 0.0, 1.0), 2, used_names=used) == "Part.top_1"
    assert classify_semantic_face_name("Part", "cylinder", None, 3, used_names=used) == "Part.cyl_3"


@pytest.mark.occ
def test_occ_iges_roundtrip_heal_solidify_and_step_export(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    box = BRepPrimAPI_MakeBox(50.0, 30.0, 20.0).Shape()  # 30000 mm3
    iges_path = write_occ_shape_to_iges(box, tmp_path / "roundtrip_box.igs")
    assert iges_path.is_file()

    # Pure-Python text summary should see entities
    text_summary = inspect_iges_text(iges_path.read_text(encoding="latin-1"))
    assert text_summary.directory_entries > 0

    res = import_and_heal_iges(
        iges_path,
        options=IgesHealOptions(sew_tol_mm=1e-2, solidify=True, semantic_prefix="HealedBox"),
    )
    assert res.success is True
    assert res.is_valid_brep is True
    assert res.is_solid is True
    assert res.n_faces_healed == 6
    assert res.n_free_edges == 0
    assert res.volume_mm3 == pytest.approx(30000.0, rel=1e-3)
    assert "HealedBox.top" in res.semantic_face_names.values()
    assert "HealedBox.bottom" in res.semantic_face_names.values()
    assert BRepCheck_Analyzer(res.shape).IsValid()

    step_path = tmp_path / "healed_iges_box.step"
    writer = STEPControl_Writer()
    writer.Transfer(res.shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
