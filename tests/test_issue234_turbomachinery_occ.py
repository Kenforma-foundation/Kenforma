"""Live-OCC B-Rep validity & STEP export tests for Issue #234 turbomachinery primitives."""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureEvaluator, export_step
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _occ_metrics(shape) -> tuple[bool, float, tuple[float, float, float, float, float, float]]:
    """Return (is_valid, volume_mm3, bbox_mm) via OCCT 8.0.1.2."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol = float(props.Mass())
    box = Bnd_Box()
    brepbndlib.AddOptimal(shape, box, True, False)
    bounds = tuple(float(v) for v in box.Get())
    return valid, vol, bounds


def _new_part(name: str) -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.inconel(),
        registry=ColorRegistry(),
    )


@pytest.mark.occ
def test_axial_blisk_rotor_60mm_od_16_twisted_blades_valid_and_step_export(tmp_path: Path):
    """60 mm OD axial blisk rotor with 16 twisted blades and root fillet."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    part = _new_part('axial_blisk_60mm')
    part.axial_blade_row(
        blade_count=16,
        hub_radius=18.0 * mm,
        tip_radius=30.0 * mm,
        axial_chord=12.0 * mm,
        tip_clearance=0.2 * mm,
        hub_kind='blisk',
        hub_bore_radius=6.0 * mm,
        root_fillet=0.5 * mm,
        camber_family='circular_arc',
        thickness_family='naca4',
        stacking='cg',
        stations=[
            {'s': 0.0, 'beta1': 28.0 * degree, 'beta2': -10.0 * degree, 'thickness': 1.4 * mm},
            {'s': 0.5, 'beta1': 40.0 * degree, 'beta2': 8.0 * degree, 'thickness': 1.1 * mm},
            {'s': 1.0, 'beta1': 50.0 * degree, 'beta2': 24.0 * degree, 'thickness': 0.85 * mm},
        ],
        name='RotorStage1',
    )

    solid, _warnings = FeatureEvaluator(part).evaluate()
    valid, vol_mm3, (xmin, ymin, zmin, xmax, ymax, zmax) = _occ_metrics(solid)
    assert valid is True
    assert vol_mm3 > 8_000.0
    # 60 mm OD -> radius ~29.8 mm (with 0.2 mm tip clearance)
    assert xmax == pytest.approx(29.8, abs=0.8)
    assert xmin == pytest.approx(-29.8, abs=0.8)
    assert ymax == pytest.approx(29.8, abs=0.8)
    assert (zmax - zmin) >= 12.0

    step_path = tmp_path / 'axial_blisk_60mm.step'
    res = export_step(part, str(step_path))
    assert res.success, res.errors
    assert step_path.is_file() and step_path.stat().st_size > 10_000


@pytest.mark.occ
def test_split_stator_nozzle_ring_valid_and_step_export(tmp_path: Path):
    """Shrouded axial stator nozzle ring split cleanly between vanes."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    part = _new_part('split_stator_ring')
    part.axial_blade_row(
        blade_count=12,
        hub_radius=18.0 * mm,
        tip_radius=29.0 * mm,
        axial_chord=10.0 * mm,
        hub_kind='stator_rings',
        hub_bore_radius=15.0 * mm,
        shroud_thickness=2.5 * mm,
        split_stator=True,
        camber_family='parabolic',
        thickness_family='dca',
        name='SplitNozzle',
    )

    solid, _warnings = FeatureEvaluator(part).evaluate()
    valid, vol_mm3, (xmin, _ymin, _zmin, xmax, _ymax, _zmax) = _occ_metrics(solid)
    assert valid is True
    assert vol_mm3 > 5_000.0
    assert xmax == pytest.approx(31.5, abs=0.6)
    assert xmin == pytest.approx(-31.5, abs=0.6)

    # Split stator produces 2 half-ring solids
    n_solids = 0
    exp = TopExp_Explorer(solid, TopAbs_SOLID)
    while exp.More():
        n_solids += 1
        exp.Next()
    assert n_solids == 2

    step_path = tmp_path / 'split_stator.step'
    res = export_step(part, str(step_path))
    assert res.success, res.errors
    assert step_path.is_file() and step_path.stat().st_size > 5_000


@pytest.mark.occ
@pytest.mark.parametrize('shrouded', [False, True])
def test_centrifugal_impeller_70mm_od_12_main_12_splitters_valid_and_step_export(
    tmp_path: Path, shrouded: bool,
):
    """70 mm OD backswept centrifugal impeller (12 main + 12 splitters, open & shrouded)."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    tag = 'shrouded' if shrouded else 'open'
    part = _new_part(f'impeller_70mm_{tag}')
    part.centrifugal_impeller(
        main_blade_count=12,
        hub_inlet_radius=9.0 * mm,
        shroud_inlet_radius=20.0 * mm,
        exit_radius=35.0 * mm,
        exit_width=6.0 * mm,
        axial_length=22.0 * mm,
        inlet_blade_angle=35.0 * degree,
        exit_blade_angle=-30.0 * degree,
        blade_thickness=1.2 * mm,
        blade_thickness_tip=0.9 * mm,
        splitter_count=12,
        splitter_start=0.35,
        splitter_pitch_offset=0.5,
        shrouded=shrouded,
        shroud_thickness=2.0 * mm,
        backface_thickness=3.0 * mm,
        bore_radius=4.5 * mm,
        name=f'Impeller_{tag}',
    )

    solid, _warnings = FeatureEvaluator(part).evaluate()
    valid, vol_mm3, (xmin, ymin, zmin, xmax, ymax, zmax) = _occ_metrics(solid)
    assert valid is True
    assert vol_mm3 > 15_000.0
    # 70 mm OD -> radius 35 mm; axial extent ~25 mm (22 mm + 3 mm backface)
    assert xmax == pytest.approx(35.0, abs=2.5)
    assert xmin == pytest.approx(-35.0, abs=2.5)
    assert ymax == pytest.approx(35.0, abs=2.5)
    assert zmax == pytest.approx(25.0, abs=0.5)
    assert zmin <= 0.5

    step_path = tmp_path / f'impeller_70mm_{tag}.step'
    res = export_step(part, str(step_path))
    assert res.success, res.errors
    assert step_path.is_file() and step_path.stat().st_size > 15_000
