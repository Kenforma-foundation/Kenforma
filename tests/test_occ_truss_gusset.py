"""Tests for OCC Structural I-Beam / Truss Joint & Gusset-Plate Builder (AISC 360)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.occ_truss_gusset import (
    GussetJointSpec,
    IBeamSectionSpec,
    analyze_ibeam_gusset_joint,
    build_ibeam_gusset_joint_occ,
    compute_ibeam_section_properties,
    get_truss_gusset_preset,
)
from kenforma.units import mm


def test_ibeam_section_properties_w200x46():
    beam, _, _ = get_truss_gusset_preset('w200x46_standard')
    sec = compute_ibeam_section_properties(beam)

    hw = 203.0 - 2.0 * 11.0
    expected_area = 2.0 * 203.0 * 11.0 + hw * 7.2
    expected_ix = (203.0 * 203.0 ** 3 - (203.0 - 7.2) * hw ** 3) / 12.0
    expected_iy = (2.0 * 11.0 * 203.0 ** 3 + hw * 7.2 ** 3) / 12.0
    expected_sx = expected_ix / (0.5 * 203.0)
    expected_zx = 203.0 * 11.0 * (203.0 - 11.0) + 0.25 * 7.2 * hw ** 2
    expected_ry = math.sqrt(expected_iy / expected_area)

    assert sec.clear_web_height_mm == pytest.approx(hw, rel=1e-9)
    assert sec.area_mm2 == pytest.approx(expected_area, rel=1e-9)
    assert sec.ix_mm4 == pytest.approx(expected_ix, rel=1e-9)
    assert sec.iy_mm4 == pytest.approx(expected_iy, rel=1e-9)
    assert sec.sx_mm3 == pytest.approx(expected_sx, rel=1e-9)
    assert sec.zx_mm3 == pytest.approx(expected_zx, rel=1e-9)
    assert sec.ry_mm == pytest.approx(expected_ry, rel=1e-9)
    assert sec.zx_mm3 > sec.sx_mm3


def test_aisc_gusset_sizing_closed_form():
    beam, gusset, load_kn = get_truss_gusset_preset('w200x46_standard')
    res = analyze_ibeam_gusset_joint(beam, gusset, axial_load_kn=load_kn, shear_load_kn=40.0, moment_knm=20.0)

    # Whitmore 30-deg spread: g_b=70, L_b=2*65=130 -> 70 + 260*tan(30) = 220.111 mm, capped at hp=160 mm
    expected_whitmore = 70.0 + 2.0 * 130.0 * math.tan(math.radians(30.0))
    assert res.whitmore_width_mm == pytest.approx(expected_whitmore, rel=1e-6)
    assert res.effective_whitmore_width_mm == pytest.approx(160.0, rel=1e-9)
    assert res.phi_whitmore_kn == pytest.approx(0.90 * 250.0 * 160.0 * 12.0 * 1e-3, rel=1e-9)

    # Bolt-group shear: 6 M20 bolts, single shear, Fnv=372 MPa, phi=0.75
    expected_bolt_kn = 0.75 * 6 * 1 * 372.0 * (0.25 * math.pi * 20.0 ** 2) * 1e-3
    assert res.n_bolts == 6
    assert res.hole_diameter_mm == pytest.approx(22.0, rel=1e-9)
    assert res.phi_bolt_shear_kn == pytest.approx(expected_bolt_kn, rel=1e-9)

    # Block shear tear-out (AISC J4.3): lv = 130 + 45 = 175 mm
    agv = 2.0 * 175.0 * 12.0
    anv = 2.0 * (175.0 - 2.5 * 22.0) * 12.0
    ant = (70.0 - 22.0) * 12.0
    rn_rupt = 0.60 * 400.0 * anv + 1.0 * 400.0 * ant
    rn_yld = 0.60 * 250.0 * agv + 1.0 * 400.0 * ant
    expected_bs_kn = 0.75 * min(rn_rupt, rn_yld) * 1e-3
    assert res.agv_mm2 == pytest.approx(agv, rel=1e-9)
    assert res.anv_mm2 == pytest.approx(anv, rel=1e-9)
    assert res.ant_mm2 == pytest.approx(ant, rel=1e-9)
    assert res.phi_block_shear_kn == pytest.approx(expected_bs_kn, rel=1e-9)

    assert res.passes_aisc is True
    assert res.governing_safety_factor > 1.0
    payload = json.dumps(res.to_dict())
    assert '"passes_aisc": true' in payload


def test_single_row_block_shear_and_overload_failure():
    beam, _, _ = get_truss_gusset_preset('w200x46_standard')
    gusset_1row = GussetJointSpec(
        plate_length=240.0 * mm,
        plate_height=100.0 * mm,
        plate_thickness=10.0 * mm,
        bolt_diameter=16.0 * mm,
        bolt_rows=1,
        bolt_cols=3,
        bolt_pitch_x=60.0 * mm,
        bolt_gage_y=50.0 * mm,
        edge_distance_x=40.0 * mm,
        edge_distance_y=40.0 * mm,
    )
    res_ok = analyze_ibeam_gusset_joint(beam, gusset_1row, axial_load_kn=120.0)
    assert res_ok.n_bolts == 3
    assert res_ok.agv_mm2 == pytest.approx((120.0 + 40.0) * 10.0, rel=1e-9)
    assert res_ok.ant_mm2 == pytest.approx((40.0 - 0.5 * 18.0) * 10.0, rel=1e-9)
    assert res_ok.passes_aisc is True

    res_fail = analyze_ibeam_gusset_joint(beam, gusset_1row, axial_load_kn=900.0)
    assert res_fail.passes_aisc is False
    assert res_fail.governing_safety_factor < 1.0


def test_bending_governed_mode_and_heavy_preset():
    beam, gusset, load_kn = get_truss_gusset_preset('w310x97_heavy')
    res = analyze_ibeam_gusset_joint(beam, gusset, axial_load_kn=load_kn, moment_knm=600.0)
    assert res.governing_mode == 'beam_bending'
    assert res.passes_aisc is False

    with pytest.raises(KeyError, match='Unknown preset'):
        get_truss_gusset_preset('nonexistent_beam')


def test_validation_guards():
    beam, gusset, _ = get_truss_gusset_preset('w200x46_standard')

    with pytest.raises(TypeError, match='Pint length Quantity'):
        bad_beam = IBeamSectionSpec(
            depth=203.0,  # type: ignore[arg-type]
            flange_width=203.0 * mm,
            flange_thickness=11.0 * mm,
            web_thickness=7.2 * mm,
            member_length=600.0 * mm,
        )
        compute_ibeam_section_properties(bad_beam)

    with pytest.raises(ValueError, match='clear web height'):
        tall_gusset = GussetJointSpec(
            plate_length=260.0 * mm,
            plate_height=200.0 * mm,
            plate_thickness=12.0 * mm,
            bolt_diameter=20.0 * mm,
        )
        analyze_ibeam_gusset_joint(beam, tall_gusset, axial_load_kn=100.0)

    with pytest.raises(ValueError, match='plate_length'):
        short_gusset = GussetJointSpec(
            plate_length=150.0 * mm,
            plate_height=160.0 * mm,
            plate_thickness=12.0 * mm,
            bolt_diameter=20.0 * mm,
        )
        analyze_ibeam_gusset_joint(beam, short_gusset, axial_load_kn=100.0)

    with pytest.raises(ValueError, match='u_bs'):
        bad_ubs = GussetJointSpec(
            plate_length=260.0 * mm,
            plate_height=160.0 * mm,
            plate_thickness=12.0 * mm,
            bolt_diameter=20.0 * mm,
            u_bs=1.5,
        )
        analyze_ibeam_gusset_joint(beam, bad_ubs, axial_load_kn=100.0)


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.fem.occ_truss_gusset; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
@pytest.mark.parametrize('preset_name', ['w200x46_standard', 'w310x97_heavy'])
def test_build_ibeam_gusset_joint_occ_valid_volume_and_bbox(preset_name: str):
    beam, gusset, load_kn = get_truss_gusset_preset(preset_name)
    out = build_ibeam_gusset_joint_occ(beam, gusset, axial_load_kn=load_kn)

    assert out.is_valid is True
    assert out.volume_mm3 > 0.0
    assert out.volume_rel_error < 1e-6
    assert out.n_bolt_holes == gusset.bolt_rows * gusset.bolt_cols

    d = float(beam.depth.to(mm).magnitude)
    bf = float(beam.flange_width.to(mm).magnitude)
    tw = float(beam.web_thickness.to(mm).magnitude)
    length_mm = float(beam.member_length.to(mm).magnitude)
    tg = float(gusset.plate_thickness.to(mm).magnitude)

    assert out.bbox_min_mm[0] == pytest.approx(0.0, abs=1e-4)
    assert out.bbox_max_mm[0] == pytest.approx(length_mm, abs=1e-4)
    assert out.bbox_min_mm[1] == pytest.approx(-0.5 * d, abs=1e-4)
    assert out.bbox_max_mm[1] == pytest.approx(0.5 * d, abs=1e-4)
    assert out.bbox_min_mm[2] == pytest.approx(-0.5 * bf, abs=1e-4)
    assert out.bbox_max_mm[2] == pytest.approx(max(0.5 * bf, 0.5 * tw + tg), abs=1e-4)

    summary = json.dumps(out.to_dict())
    assert '"is_valid": true' in summary
