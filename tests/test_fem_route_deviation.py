"""Tests for ThermoMechanicalStudy, route_flex_tube, and analyze_deviation."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.analysis import DeviationReport, DeviationSample, analyze_deviation
from kenforma.fem import (
    ALUMINUM_6061_T6,
    CTE_PER_K,
    STEEL_1018,
    FixedDisplacementBC,
    FixedTemperatureBC,
    ThermoMechanicalResult,
    ThermoMechanicalStudy,
)
from kenforma.routing import BendViolation, FlexTubeRoute, FlexTubeSpec, route_flex_tube
from kenforma.units import _ureg, mm

K = _ureg.kelvin


# ── Thermo-Mechanical FEM ────────────────────────────────────────────────────

def test_thermo_mechanical_moose_deck_and_constrained_bar():
    study = ThermoMechanicalStudy(
        'turbine_shaft',
        material=STEEL_1018,
        reference_temperature=300.0 * K,
        operating_temperature=500.0 * K,
        fixed_temperatures=[FixedTemperatureBC('Shaft.hot', 500.0 * K)],
        fixed_displacements=[FixedDisplacementBC('Shaft.root')],
    )
    deck = study.generate_moose_deck()
    assert deck == study.generate_moose_deck()
    assert 'type = HeatConduction' in deck
    assert 'type = ComputeThermalExpansionEigenstrain' in deck
    assert 'type = StressDivergenceTensors' in deck
    assert 'stress_free_temperature = 300' in deck
    assert "boundary = 'Shaft.hot'" in deck
    assert "boundary = 'Shaft.root'" in deck

    res = study.solve_constrained_bar_analytic()
    assert isinstance(res, ThermoMechanicalResult)
    expected_sigma = -STEEL_1018.youngs_modulus_pa * CTE_PER_K['STEEL_1018'] * 200.0
    assert res.delta_t_k == pytest.approx(200.0, rel=1e-9)
    assert res.thermal_strain == pytest.approx(CTE_PER_K['STEEL_1018'] * 200.0, rel=1e-9)
    assert res.axial_stress_pa == pytest.approx(expected_sigma, rel=1e-9)
    assert res.axial_stress_pa < 0.0  # compression on heating

    payload = json.loads(json.dumps(study.to_dict()))
    assert payload['study_kind'] == 'thermo_mechanical'
    assert payload['reference_temperature_k'] == pytest.approx(300.0)


def test_thermo_mechanical_thick_cylinder_and_pint_refusals():
    study = ThermoMechanicalStudy(
        'combustor_liner',
        material=ALUMINUM_6061_T6,
        reference_temperature=293.15 * K,
    )
    res = study.solve_thick_cylinder_analytic(
        20.0 * mm, 30.0 * mm, t_inner=450.0 * K, t_outer=350.0 * K
    )
    assert res.model == 'thick_walled_cylinder'
    assert res.hoop_stress_inner_pa is not None and res.hoop_stress_inner_pa < 0.0
    assert res.hoop_stress_outer_pa is not None and res.hoop_stress_outer_pa > 0.0
    assert res.max_abs_stress_pa == pytest.approx(
        max(abs(res.hoop_stress_inner_pa), abs(res.hoop_stress_outer_pa)), rel=1e-9
    )

    with pytest.raises(TypeError):
        ThermoMechanicalStudy('bad', reference_temperature=300.0)
    with pytest.raises(TypeError):
        study.solve_thick_cylinder_analytic(20.0, 30.0 * mm, t_inner=450.0 * K, t_outer=350.0 * K)


# ── Flexible 3D Spline Tube Routing ──────────────────────────────────────────

def test_flex_tube_straight_smooth_and_bend_violation():
    straight = route_flex_tube(
        [(0 * mm, 0 * mm, 0 * mm), (100 * mm, 0 * mm, 0 * mm)],
        outer_diameter=10 * mm,
        min_bend_radius=25 * mm,
        wall_thickness=1.5 * mm,
    )
    assert isinstance(straight, FlexTubeRoute)
    assert isinstance(straight.spec, FlexTubeSpec)
    assert straight.ok is True
    assert straight.arc_length_mm == pytest.approx(100.0, rel=1e-6)
    assert straight.spec.inner_diameter_mm == pytest.approx(7.0, rel=1e-9)

    gentle = route_flex_tube(
        [
            (0 * mm, 0 * mm, 0 * mm),
            (60 * mm, 0 * mm, 0 * mm),
            (120 * mm, 40 * mm, 20 * mm),
            (180 * mm, 80 * mm, 20 * mm),
        ],
        outer_diameter=8 * mm,
        min_bend_radius=20 * mm,
    )
    assert gentle.ok is True
    assert gentle.arc_length_mm > math.hypot(180.0, math.hypot(80.0, 20.0))
    assert 'cut_length_mm' in gentle.bom_csv()
    payload = json.loads(json.dumps(gentle.to_dict()))
    assert payload['ok'] is True

    sharp = route_flex_tube(
        [
            (0 * mm, 0 * mm, 0 * mm),
            (20 * mm, 0 * mm, 0 * mm),
            (20 * mm, 20 * mm, 0 * mm),
            (0 * mm, 20 * mm, 0 * mm),
        ],
        outer_diameter=10 * mm,
        min_bend_radius=40 * mm,
    )
    assert sharp.ok is False
    assert len(sharp.violations) > 0
    assert isinstance(sharp.violations[0], BendViolation)
    assert sharp.min_actual_bend_radius_mm is not None
    assert sharp.min_actual_bend_radius_mm < 40.0

    with pytest.raises(TypeError):
        route_flex_tube([(0, 0 * mm, 0 * mm), (10 * mm, 0 * mm, 0 * mm)], 10 * mm, min_bend_radius=20 * mm)
    with pytest.raises(TypeError):
        route_flex_tube([(0 * mm, 0 * mm, 0 * mm), (10 * mm, 0 * mm, 0 * mm)], 10.0, min_bend_radius=20 * mm)


@pytest.mark.occ
def test_flex_tube_occ_build_solid_watertight():
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    route = route_flex_tube(
        [
            (0 * mm, 0 * mm, 0 * mm),
            (50 * mm, 0 * mm, 0 * mm),
            (100 * mm, 40 * mm, 10 * mm),
            (150 * mm, 40 * mm, 10 * mm),
        ],
        outer_diameter=10 * mm,
        min_bend_radius=20 * mm,
        wall_thickness=1.5 * mm,
        n_samples=33,
    )
    solid = route.build_solid()
    assert BRepCheck_Analyzer(solid).IsValid()
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    expected_area = math.pi * (5.0 ** 2 - 3.5 ** 2)
    assert props.Mass() == pytest.approx(expected_area * route.arc_length_mm, rel=0.05)


# ── 3D Deviation Analysis ────────────────────────────────────────────────────

def test_deviation_analysis_numpy_box_and_sphere():
    box_ref = {'kind': 'box', 'min': (0.0, 0.0, 0.0), 'max': (10.0, 10.0, 10.0)}
    pts = [
        (5.0, 5.0, 10.0),   # on face -> 0.0
        (5.0, 5.0, 10.5),   # outside -> +0.5
        (5.0, 5.0, 9.0),    # inside -> -1.0
        (5.0, 5.0, 12.0),   # outside -> +2.0 (out of tol=1.2mm)
    ]
    rep = analyze_deviation(box_ref, pts, tolerance=1.2 * mm)
    assert isinstance(rep, DeviationReport)
    assert rep.backend == 'numpy'
    assert rep.n_points == 4
    assert rep.max_mm == pytest.approx(2.0, rel=1e-9)
    assert rep.mean_mm == pytest.approx((0.0 + 0.5 + 1.0 + 2.0) / 4.0, rel=1e-9)
    assert rep.rms_mm == pytest.approx(math.sqrt((0.0 + 0.25 + 1.0 + 4.0) / 4.0), rel=1e-9)
    assert rep.out_of_tolerance_count == 1
    assert rep.ok is False
    assert isinstance(rep.samples[2], DeviationSample)
    assert rep.samples[2].signed_distance_mm == pytest.approx(-1.0, rel=1e-9)

    sphere_ref = {'kind': 'sphere', 'center': (0.0, 0.0, 0.0), 'radius': 10.0}
    s_rep = analyze_deviation(sphere_ref, [(10.2 * mm, 0 * mm, 0 * mm), (9.8 * mm, 0 * mm, 0 * mm)], tolerance=0.5 * mm)
    assert s_rep.ok is True
    assert s_rep.samples[0].signed_distance_mm == pytest.approx(0.2, rel=1e-9)
    assert s_rep.samples[1].signed_distance_mm == pytest.approx(-0.2, rel=1e-9)
    payload = json.loads(json.dumps(s_rep.to_dict()))
    assert payload['ok'] is True

    with pytest.raises(TypeError):
        analyze_deviation(box_ref, pts, tolerance=0.5)


@pytest.mark.occ
def test_deviation_analysis_occ_box_shape():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(20.0, 20.0, 20.0).Shape()
    rep = analyze_deviation(
        box,
        [(10.0, 10.0, 20.0), (10.0, 10.0, 21.5), (10.0, 10.0, 18.0)],
        tolerance=2.0 * mm,
    )
    assert rep.backend == 'occ'
    assert rep.ok is True
    assert rep.samples[0].unsigned_distance_mm == pytest.approx(0.0, abs=1e-6)
    assert rep.samples[1].signed_distance_mm == pytest.approx(1.5, abs=1e-6)
    assert rep.samples[2].signed_distance_mm == pytest.approx(-2.0, abs=1e-6)


# ── Fresh-Subprocess Zero-Heavy-Import Probe ─────────────────────────────────

def test_zero_occ_gmsh_scipy_networkx_imports():
    # 1. kenforma.routing loads zero OCC/gmsh/scipy/networkx
    code_routing = (
        'import sys\n'
        'from kenforma.routing import FlexTubeSpec, FlexTubeRoute, BendViolation, route_flex_tube\n'
        'forbidden = ("OCC", "gmsh", "scipy", "networkx")\n'
        'bad = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]\n'
        'assert not bad, f"forbidden imports loaded: {bad}"\n'
        'print("ROUTING_ZERO_HEAVY_OK")\n'
    )
    proc1 = subprocess.run([sys.executable, '-c', code_routing], capture_output=True, text=True, check=True)
    assert 'ROUTING_ZERO_HEAVY_OK' in proc1.stdout

    # 2. All three top-level packages load zero OCC/gmsh/networkx
    code_all = (
        'import sys\n'
        'from kenforma.fem import ThermoMechanicalStudy, ThermoMechanicalResult, CTE_PER_K\n'
        'from kenforma.routing import FlexTubeSpec, FlexTubeRoute, BendViolation, route_flex_tube\n'
        'from kenforma.analysis import DeviationSample, DeviationReport, analyze_deviation\n'
        'forbidden = ("OCC", "gmsh", "networkx")\n'
        'bad = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]\n'
        'assert not bad, f"forbidden imports loaded: {bad}"\n'
        'print("ALL_PKGS_ZERO_OCC_GMSH_NX_OK")\n'
    )
    proc2 = subprocess.run([sys.executable, '-c', code_all], capture_output=True, text=True, check=True)
    assert 'ALL_PKGS_ZERO_OCC_GMSH_NX_OK' in proc2.stdout
