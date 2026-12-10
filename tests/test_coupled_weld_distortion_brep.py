"""Tests for live OCC B-Rep welding distortion & inherent-strain predictor."""
from __future__ import annotations

import pytest

from kenforma.fem.coupled_weld_distortion_brep import (
    AL_6061_WELD,
    STEEL_A36,
    WeldProcessSpec,
    analyze_brep_weld_distortion,
    predict_weld_distortion,
)


def test_zero_occ_inherent_strain_weld_distortion() -> None:
    thin = predict_weld_distortion(
        plate_thickness_mm=4.0,
        weld_length_mm=300.0,
        cross_section_area_mm2=400.0,
        material=STEEL_A36,
    )
    thick = predict_weld_distortion(
        plate_thickness_mm=12.0,
        weld_length_mm=300.0,
        cross_section_area_mm2=1200.0,
        material=STEEL_A36,
    )
    assert thin.angular_distortion_deg > thick.angular_distortion_deg
    assert thin.transverse_shrinkage_mm > thick.transverse_shrinkage_mm
    assert thin.tendon_force_kn > 10.0

    al = predict_weld_distortion(
        plate_thickness_mm=6.0,
        weld_length_mm=250.0,
        cross_section_area_mm2=600.0,
        process=WeldProcessSpec(voltage_v=22.0, current_a=150.0, travel_speed_mm_s=8.0),
        material=AL_6061_WELD,
    )
    assert al.longitudinal_shrinkage_mm > 0.0


@pytest.mark.occ
def test_live_occ_weldment_plate_distortion() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    plate = BRepPrimAPI_MakeBox(250.0, 100.0, 8.0).Shape()
    rep = analyze_brep_weld_distortion(plate)
    assert abs(rep.plate_thickness_mm - 8.0) < 1e-3
    assert abs(rep.weld_length_mm - 250.0) < 1e-3
    assert rep.angular_distortion_deg > 0.0
    assert rep.bowing_deflection_mm > 0.0
