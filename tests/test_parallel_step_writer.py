"""Tests for Parallel Per-Solid ISO 10303-21 STEP Writer."""

from __future__ import annotations

from pathlib import Path
import re
import pytest

from kenforma.export.parallel_step_writer import (
    StepSolidBlock,
    export_occ_solids_parallel_step,
    stitch_parallel_step_blocks,
)


def test_parallel_step_stitcher_renumbers_ids_deterministically_without_collisions() -> None:
    def _ser(idx: int) -> StepSolidBlock:
        return StepSolidBlock(
            solid_name=f"Part_{idx}",
            entity_lines=(
                f"#1 = MANIFOLD_SOLID_BREP('Part_{idx}',#2);",
                "#2 = CLOSED_SHELL('',(#3));",
                "#3 = ADVANCED_FACE('',(),#1,.T.);",
            ),
            max_local_id=3,
        )

    res1 = stitch_parallel_step_blocks([0, 1, 2, 3], _ser, assembly_name="QuadAsm", max_workers=4)
    res2 = stitch_parallel_step_blocks([0, 1, 2, 3], _ser, assembly_name="QuadAsm", max_workers=1)
    assert res1.step_text == res2.step_text
    assert res1.solid_count == 4
    assert res1.total_entities == 12
    assert res1.id_offsets == (0, 3, 6, 9)

    # Every entity ID #1..#12 appears exactly once on LHS
    lhs_ids = [int(m) for m in re.findall(r"^#(\d+)\s*=", res1.step_text, flags=re.MULTILINE)]
    assert lhs_ids == list(range(1, 13))
    # Part_1 (#4) references #5 (shifted from #2)
    assert "#4 = MANIFOLD_SOLID_BREP('Part_1',#5);" in res1.step_text


@pytest.mark.occ
def test_occ_parallel_step_export_stitches_multiple_solids(tmp_path: Path) -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    s1 = BRepPrimAPI_MakeBox(20.0, 20.0, 10.0).Shape()
    s2 = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(40.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 8.0, 15.0).Shape()
    out = tmp_path / "parallel_two_solids.step"
    res = export_occ_solids_parallel_step([s1, s2], out, max_workers=2)
    assert out.exists()
    assert res.solid_count == 2
    assert res.total_entities > 100
    assert res.step_text.count("MANIFOLD_SOLID_BREP") == 2
