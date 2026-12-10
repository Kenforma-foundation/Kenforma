"""Tests for Intersect Region Partitioning & Internal Fluid Cavity Extraction."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.intersect_cavity import (
    export_cavity_step,
    extract_internal_cavity,
    partition_intersect_regions,
    select_and_fuse_regions,
)


def test_validation_and_zero_occ_import_hygiene():
    with pytest.raises(ValueError, match='at least 2'):
        partition_intersect_regions([None])
    with pytest.raises(ValueError, match='cap_padding_mm'):
        extract_internal_cavity(None, cap_padding_mm=-1.0)

    code = (
        'import sys, kenforma.features.intersect_cavity; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_partition_overlapping_boxes_into_three_disjoint_regions():
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    # Two overlapping 20x20x10 boxes shifted by 10 mm in X -> 3 disjoint 10x20x10 regions (2000 mm3 each)
    b1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()
    b2 = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()

    part = partition_intersect_regions([b1, b2])
    assert part.region_count == 3
    assert part.total_volume_mm3 == pytest.approx(6000.0, rel=1e-4)
    assert all(r.is_valid for r in part.regions)
    assert json.dumps(part.to_dict())

    fused = select_and_fuse_regions(part, [0, 1])
    assert BRepCheck_Analyzer(fused).IsValid() is True


@pytest.mark.occ
def test_extract_internal_fluid_cavity_from_hollow_box_and_export_step(tmp_path: Path):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    outer = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 30.0, 20.0).Shape()
    inner = BRepPrimAPI_MakeBox(gp_Pnt(4.0, 4.0, 4.0), 32.0, 22.0, 12.0).Shape()
    vessel = BRepAlgoAPI_Cut(outer, inner).Shape()

    cav = extract_internal_cavity(vessel)
    assert cav.is_valid is True
    assert cav.cavity_volume_mm3 == pytest.approx(32.0 * 22.0 * 12.0, rel=1e-3)
    assert cav.enclosure_volume_mm3 == pytest.approx(40.0 * 30.0 * 20.0 - 32.0 * 22.0 * 12.0, rel=1e-3)
    assert 0.30 < cav.fill_fraction < 0.40
    assert json.dumps(cav.to_dict())

    step_file = export_cavity_step(cav, tmp_path / 'cavity.step')
    assert 'ISO-10303-21' in step_file.read_text(encoding='utf-8', errors='ignore')
