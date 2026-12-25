"""Plain-tier API & Pint validation tests for Issue #234 turbomachinery primitives."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


def _new_part(name: str = 'turbo_test') -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.inconel(),
        registry=ColorRegistry(),
    )


def test_turbomachinery_module_has_zero_eager_occ_imports():
    """Importing kenforma.features.turbomachinery must never eagerly import OCC."""
    code = (
        "import sys; "
        "import kenforma.features.turbomachinery; "
        "bad = [m for m in sys.modules if m.startswith('OCC')]; "
        "assert not bad, f'Forbidden eager OCC imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_axial_blade_row_registers_feature_with_pint_units_and_split_phase():
    """axial_blade_row accepts mm/inch/degree Quantities and phases split_stator mid-passage."""
    part = _new_part('axial_stator')
    node = part.axial_blade_row(
        blade_count=16,
        hub_radius=18.0 * mm,
        tip_radius=30.0 * mm,
        axial_chord=12.0 * mm,
        tip_clearance=0.25 * mm,
        hub_kind='stator_rings',
        shroud_thickness=2.5 * mm,
        root_fillet=0.6 * mm,
        split_stator=True,
        camber_family='parabolic',
        thickness_family='dca',
        stacking='cg',
        stations=[
            {'s': 0.0, 'beta1': 25.0 * degree, 'beta2': -15.0 * degree, 'thickness': 1.4 * mm},
            {'s': 0.5, 'stagger': 18.0 * degree, 'camber': 32.0 * degree, 'thickness_ratio': 0.09},
            {'s': 1.0, 'beta1': 48.0 * degree, 'beta2': 20.0 * degree, 'thickness': 0.9 * mm},
        ],
        name='NozzleRow',
    )
    assert node.kind == 'axial_blade_row'
    assert node.name == 'NozzleRow'
    assert node.params['blade_count'] == 16
    assert node.params['split_stator'] is True
    # Split plane is phased halfway between adjacent vanes (180 / 16 = 11.25 deg)
    assert node.params['split_angle_deg'] == pytest.approx(11.25, abs=1e-9)
    assert len(node.params['stations']) == 3
    assert node.params['shroud_thickness_mm'] == pytest.approx(2.5)
    assert part.get_feature('NozzleRow') is node


def test_axial_blade_row_rejects_bare_floats_and_invalid_geometry():
    """Bare floats in dimensional args must raise TypeError; bad counts/radii ValueError."""
    part = _new_part('axial_bad')
    with pytest.raises(TypeError, match='Quantity'):
        part.axial_blade_row(
            blade_count=12, hub_radius=15.0, tip_radius=30.0 * mm, axial_chord=10.0 * mm,
        )
    with pytest.raises(TypeError, match='Quantity'):
        part.axial_blade_row(
            blade_count=12, hub_radius=15.0 * mm, tip_radius=30.0 * mm, axial_chord=10.0 * mm,
            stations=[
                {'s': 0.0, 'beta1': 25.0, 'beta2': -10.0 * degree},
                {'s': 1.0, 'beta1': 45.0 * degree, 'beta2': 20.0 * degree},
            ],
        )
    with pytest.raises(ValueError, match='tip_radius'):
        part.axial_blade_row(
            blade_count=12, hub_radius=30.0 * mm, tip_radius=20.0 * mm, axial_chord=10.0 * mm,
        )
    with pytest.raises(ValueError, match='blade_count'):
        part.axial_blade_row(
            blade_count=0, hub_radius=15.0 * mm, tip_radius=30.0 * mm, axial_chord=10.0 * mm,
        )


def test_centrifugal_impeller_registers_feature_with_inch_and_mm_units():
    """centrifugal_impeller validates Pint quantities, splitters, shroud, and bore."""
    part = _new_part('centrifugal_comp')
    node = part.centrifugal_impeller(
        main_blade_count=12,
        hub_inlet_radius=8.0 * mm,
        shroud_inlet_radius=19.0 * mm,
        exit_radius=35.0 * mm,
        exit_width=5.5 * mm,
        axial_length=22.0 * mm,
        inlet_blade_angle=38.0 * degree,
        exit_blade_angle=-32.0 * degree,
        wrap_angle=45.0 * degree,
        blade_thickness=1.2 * mm,
        blade_thickness_tip=0.8 * mm,
        splitter_count=12,
        splitter_start=0.38,
        splitter_pitch_offset=0.5,
        shrouded=True,
        shroud_thickness=2.0 * mm,
        backface_thickness=3.0 * mm,
        bore_radius=4.0 * mm,
        name='MainImpeller',
    )
    assert node.kind == 'centrifugal_impeller'
    assert node.params['main_blade_count'] == 12
    assert node.params['splitter_count'] == 12
    assert node.params['shrouded'] is True
    assert node.params['exit_radius_mm'] == pytest.approx(35.0)
    assert node.params['wrap_angle_deg'] == pytest.approx(45.0)

    # Also verify imperial units convert cleanly
    imp_in = _new_part('imp_inch').centrifugal_impeller(
        main_blade_count=8,
        hub_inlet_radius=0.5 * inch,
        shroud_inlet_radius=1.0 * inch,
        exit_radius=2.0 * inch,
        exit_width=0.25 * inch,
        axial_length=1.0 * inch,
    )
    assert math.isclose(imp_in.params['exit_radius_mm'], 50.8, rel_tol=1e-6)


def test_centrifugal_impeller_rejects_bare_floats_and_bad_splitter_count():
    part = _new_part('imp_bad')
    with pytest.raises(TypeError, match='Quantity'):
        part.centrifugal_impeller(
            main_blade_count=10,
            hub_inlet_radius=8.0,
            shroud_inlet_radius=18.0 * mm,
            exit_radius=35.0 * mm,
            exit_width=5.0 * mm,
            axial_length=20.0 * mm,
        )
    with pytest.raises(ValueError, match='splitter_count'):
        part.centrifugal_impeller(
            main_blade_count=10,
            hub_inlet_radius=8.0 * mm,
            shroud_inlet_radius=18.0 * mm,
            exit_radius=35.0 * mm,
            exit_width=5.0 * mm,
            axial_length=20.0 * mm,
            splitter_count=5,
        )
