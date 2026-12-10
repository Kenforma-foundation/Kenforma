"""Tests for Multi-Part 3D AM Build-Plate Packing, Batch Time/Cost & SVG Layout."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.additive.build_plate import (
    BuildPlateBatchResult,
    BuildPlatePart,
    PrinterBuildVolume,
    pack_build_plate,
)
from kenforma.units import degree, inch, mm


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.additive.build_plate must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.additive.build_plate; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_batch_packing_shared_recoating_savings_z_overflow_and_svg():
    """Batch packing shares recoat layers (< sum of singles), flags tall parts, and writes valid SVG."""
    printer = PrinterBuildVolume(
        x_size=220.0 * mm,
        y_size=220.0 * mm,
        z_height=150.0 * mm,
        part_spacing=5.0 * mm,
        margin=5.0 * mm,
        process='sls_pa12',
        recoat_time_per_layer_s=6.0,
    )
    part_a = BuildPlatePart('bracket', 60.0 * mm, 40.0 * mm, 50.0 * mm, volume_cm3=18.0, quantity=4)
    tall = BuildPlatePart('tower_too_tall', 40.0 * mm, 40.0 * mm, 200.0 * mm, volume_cm3=25.0, quantity=1)

    batch = pack_build_plate([part_a, tall], printer)
    assert isinstance(batch, BuildPlateBatchResult)
    assert batch.z_height_exceeded_ids == ('tower_too_tall',)
    assert batch.total_plates == 1
    assert batch.total_parts_placed == 4
    assert batch.total_part_mass_g > 0.0
    assert batch.total_material_cost_usd > 0.0

    # Shared recoating layers make 1 batch of 4 strictly faster than 4 separate single prints
    single = pack_build_plate(
        [BuildPlatePart('bracket', 60.0 * mm, 40.0 * mm, 50.0 * mm, volume_cm3=18.0, quantity=1)],
        printer,
    )
    assert batch.total_build_time_hr < 4.0 * single.total_build_time_hr

    # Verify XML-valid SVG layout and JSON roundtrip
    root = ET.fromstring(batch.to_svg(0))
    assert root.tag.endswith('svg')
    decoded = json.loads(json.dumps(batch.to_dict()))
    assert decoded['total_parts_placed'] == 4
    assert decoded['z_height_exceeded_ids'] == ['tower_too_tall']


def test_multi_plate_spillover_and_inch_mm_parity():
    """Parts exceeding one plate spill onto plate 2; inch and mm inputs match exactly."""
    p_mm = PrinterBuildVolume(254.0 * mm, 254.0 * mm, 254.0 * mm, part_spacing=5.08 * mm, margin=5.08 * mm)
    p_in = PrinterBuildVolume(10.0 * inch, 10.0 * inch, 10.0 * inch, part_spacing=0.2 * inch, margin=0.2 * inch)

    part_mm = BuildPlatePart('block', 101.6 * mm, 101.6 * mm, 25.4 * mm, volume_cm3=30.0, quantity=6)
    part_in = BuildPlatePart('block', 4.0 * inch, 4.0 * inch, 1.0 * inch, volume_cm3=30.0, quantity=6)

    r_mm = pack_build_plate([part_mm], p_mm)
    r_in = pack_build_plate([part_in], p_in)
    assert r_mm.total_plates == 2
    assert r_mm.total_plates == r_in.total_plates
    assert r_mm.total_build_time_hr == pytest.approx(r_in.total_build_time_hr, rel=1e-6)
    assert r_mm.total_material_cost_usd == pytest.approx(r_in.total_material_cost_usd, rel=1e-6)


def test_pint_and_validation_refusals():
    """Bare numbers, wrong units, and invalid specs raise TypeError/ValueError."""
    with pytest.raises(TypeError):
        BuildPlatePart('p1', 50.0, 50.0 * mm, 20.0 * mm, volume_cm3=10.0)
    with pytest.raises(TypeError):
        BuildPlatePart('p1', 50.0 * degree, 50.0 * mm, 20.0 * mm, volume_cm3=10.0)
    with pytest.raises(TypeError):
        PrinterBuildVolume(200.0, 200.0 * mm, 200.0 * mm)
    with pytest.raises(ValueError):
        PrinterBuildVolume(200.0 * mm, 200.0 * mm, 200.0 * mm, process='unknown_proc')
    with pytest.raises(ValueError):
        pack_build_plate([], PrinterBuildVolume(200.0 * mm, 200.0 * mm, 200.0 * mm))
