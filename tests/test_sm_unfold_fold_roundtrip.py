"""Tests for Unfold -> Flat-State Cuts Across Bends -> Fold 3D round-trip (Sprint 97 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.sheet_metal.unfold_fold_roundtrip import (
    FlatCutout,
    UnfoldFoldSpec,
    build_unfold_fold_roundtrip_brep,
    run_unfold_cut_fold_roundtrip,
)
from kenforma.units import mm


def test_unfold_cut_across_bend_and_fold_preserves_faces_and_area() -> None:
    spec = UnfoldFoldSpec(
        part_width=80.0 * mm,
        base_length=70.0 * mm,
        flange_length=50.0 * mm,
        thickness=2.0 * mm,
        bend_radius=4.0 * mm,
    )
    # Cut 1 straddles the bend zone [64, ~71.66]; Cut 2 lies wholly on base
    cuts = [
        FlatCutout('Slot_Bend', u_min_mm=60.0, u_max_mm=78.0, v_min_mm=25.0, v_max_mm=55.0),
        FlatCutout('Hole_Base', u_min_mm=15.0, u_max_mm=25.0, v_min_mm=30.0, v_max_mm=50.0),
    ]
    res = run_unfold_cut_fold_roundtrip(spec, cuts)
    assert res.n_cuts_crossing_bend == 1
    assert res.area_conservation_error_mm2 < 1e-9
    assert res.net_flat_area_mm2 == pytest.approx(res.net_folded_area_mm2)
    assert res.cut_splits[0].crosses_bend_zone is True
    assert res.cut_splits[0].bend_zone_overlap_area_mm2 > 100.0
    assert res.cut_splits[1].crosses_bend_zone is False
    # All base/bend/flange + cut faces preserved in folded 3D state
    assert 'Base.outer' in res.preserved_face_ids
    assert 'Bend_0.outer' in res.preserved_face_ids
    assert 'Flange_0.outer' in res.preserved_face_ids
    assert 'Slot_Bend.bend_wall' in res.preserved_face_ids
    assert 'Hole_Base.base_wall' in res.preserved_face_ids


@pytest.mark.occ
def test_unfold_fold_roundtrip_brep() -> None:
    spec = UnfoldFoldSpec()
    cuts = [FlatCutout('Slot_Bend', u_min_mm=60.0, u_max_mm=78.0, v_min_mm=25.0, v_max_mm=55.0)]
    res = build_unfold_fold_roundtrip_brep(spec, cuts)
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.volume_mm3 > 10_000.0
    assert res.roundtrip.n_cuts_crossing_bend == 1


def test_unfold_fold_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sheet_metal.unfold_fold_roundtrip import UnfoldFoldSpec, run_unfold_cut_fold_roundtrip\n'
        'r = run_unfold_cut_fold_roundtrip(UnfoldFoldSpec())\n'
        'assert r.area_conservation_error_mm2 == 0.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
