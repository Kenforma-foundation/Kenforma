"""Tests for Live OCC B-Rep Modal & Random Vibration (PSD Grms) Solver."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.coupled_modal_brep import (
    ExtractedInertiaProps,
    ModalMountSpec,
    analyze_brep_modal,
    solve_coupled_modal,
)


def test_pure_modal_6dof_and_zero_occ_import_hygiene():
    inertia = ExtractedInertiaProps(
        volume_mm3=200000.0,
        mass_kg=0.54,
        center_of_mass_mm=(50.0, 40.0, 12.5),
        principal_inertia_kg_m2=(3.2e-4, 5.1e-4, 7.8e-4),
        bbox_mm=(100.0, 80.0, 25.0),
    )
    res = solve_coupled_modal(inertia, ModalMountSpec(excitation_freq_hz=80.0))
    assert len(res.modes_hz) == 6
    assert list(res.modes_hz) == sorted(res.modes_hz)
    assert res.fundamental_hz > 0.0
    assert res.elastic_bending_hz > 0.0
    assert res.rss_total_grms > res.peak_miles_grms > 0.0
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='damping_ratio_zeta'):
        ModalMountSpec(damping_ratio_zeta=1.5)

    code = (
        'import sys, kenforma.fem.coupled_modal_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_heavier_steel_block_has_lower_fundamental_freq_than_aluminum():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 90.0, 70.0, 20.0).Shape()
    r_al = analyze_brep_modal(box, ModalMountSpec(density_kg_m3=2700.0))
    r_st = analyze_brep_modal(box, ModalMountSpec(density_kg_m3=7850.0))

    assert r_st.inertia.mass_kg > 2.5 * r_al.inertia.mass_kg
    assert r_st.fundamental_hz < r_al.fundamental_hz
    assert len(r_al.modes) == 6
