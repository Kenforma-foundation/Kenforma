"""Tests for CAM v6: 2-Axis CNC Lathe / Turning Toolpath & G76 Threading."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.cam.turning_lathe import (
    LatheCuttingParams,
    LatheOperationResult,
    LatheThreadResult,
    LatheTool,
    generate_lathe_threading_gcode,
    generate_od_turning_toolpath,
)
from kenforma.units import degree, inch, mm


def _default_tool_and_params() -> tuple[LatheTool, LatheCuttingParams]:
    tool = LatheTool(kind='od_rough', nose_radius=0.8 * mm, tool_number=1)
    params = LatheCuttingParams(
        spindle_rpm=1200.0,
        feed_mm_per_rev=0.25,
        depth_of_cut=2.0 * mm,
        finish_allowance=0.5 * mm,
        clearance_x=2.0 * mm,
        clearance_z=2.0 * mm,
    )
    return tool, params


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.cam.turning_lathe pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.cam.turning_lathe as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "generate_od_turning_toolpath")\n'
        'assert hasattr(m, "generate_lathe_threading_gcode")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_stepped_shaft_od_turning_gouge_free_mrr_and_gcode() -> None:
    """Stepped shaft OD rough+finish passes: gouge-free X >= profile, exact MRR & ISO G-code."""
    tool, params = _default_tool_and_params()
    # 2-step shaft: D=20 mm for z in [0, -25], D=32 mm for z in [-25, -55]
    profile = [(20.0, 0.0), (20.0, -25.0), (32.0, -25.0), (32.0, -55.0)]
    res = generate_od_turning_toolpath(
        profile_xz_mm=profile,
        stock_diameter=40.0 * mm,
        tool=tool,
        params=params,
        program_number=6001,
    )
    assert isinstance(res, LatheOperationResult)
    assert res.rough_passes >= 4
    assert res.finish_passes == 1
    assert res.cycle_time_s > 0.0

    # Analytical MRR volume: V_stock(D=40, L=55) - V_step1(D=20, L=25) - V_step2(D=32, L=30)
    expected_mrr = (
        0.25 * math.pi * (40.0 ** 2) * 55.0
        - 0.25 * math.pi * (20.0 ** 2) * 25.0
        - 0.25 * math.pi * (32.0 ** 2) * 30.0
    )
    assert res.material_removal_mm3 == pytest.approx(expected_mrr, rel=1e-6)

    # Gouge-free invariant: every cutting move X >= true shaft diameter at its Z
    for mv in res.moves:
        if mv.kind == 'G01':
            true_d = 32.0 if mv.z_mm < -25.0 - 1e-6 else 20.0
            assert mv.x_dia_mm >= true_d - 1e-6, (
                f'Lathe gouge at Z={mv.z_mm:.3f}: X={mv.x_dia_mm:.3f} < {true_d}'
            )

    # Fanuc/Haas turning ISO G-code syntax
    for token in ('O6001', 'G18', 'G21', 'G97', 'G99', 'T0101', 'S1200 M03', 'G00', 'G01', 'M05', 'M30'):
        assert token in res.gcode
    assert '"finish_passes": 1' in json.dumps(res.to_dict())

    # Inch/mm equivalence for stock_diameter
    res_in = generate_od_turning_toolpath(
        profile_xz_mm=profile,
        stock_diameter=(40.0 / 25.4) * inch,
        tool=tool,
        params=params,
    )
    assert res_in.material_removal_mm3 == pytest.approx(res.material_removal_mm3, rel=1e-6)
    assert res_in.cycle_time_s == pytest.approx(res.cycle_time_s, rel=1e-6)


def test_iso_metric_m20x2_5_g76_threading_and_inch_parity() -> None:
    """M20x2.5 external thread produces exact minor diameter & two-line Fanuc G76."""
    res = generate_lathe_threading_gcode(
        major_diameter=20.0 * mm,
        pitch=2.5 * mm,
        thread_length=30.0 * mm,
        z_start=0.0 * mm,
        passes=6,
        spindle_rpm=800.0,
        program_number=6002,
    )
    assert isinstance(res, LatheThreadResult)
    expected_minor = 20.0 - 1.22687 * 2.5
    assert res.minor_diameter_mm == pytest.approx(expected_minor, rel=1e-6)
    assert res.thread_height_mm == pytest.approx(0.5 * (20.0 - expected_minor), rel=1e-6)
    assert 'O6002' in res.gcode
    assert 'G76 P020060' in res.gcode
    assert f'G76 X{expected_minor:.3f} Z-30.000' in res.gcode
    assert 'F2.500' in res.gcode
    assert '"passes": 6' in json.dumps(res.to_dict())

    # Inch/mm parity
    res_in = generate_lathe_threading_gcode(
        major_diameter=(20.0 / 25.4) * inch,
        pitch=(2.5 / 25.4) * inch,
        thread_length=(30.0 / 25.4) * inch,
    )
    assert res_in.minor_diameter_mm == pytest.approx(res.minor_diameter_mm, rel=1e-6)


def test_pint_type_error_and_domain_refusals() -> None:
    """Bare floats/wrong units raise TypeError; invalid stock/profile raises ValueError."""
    tool, params = _default_tool_and_params()
    with pytest.raises(TypeError, match='nose_radius'):
        LatheTool(kind='od_rough', nose_radius=0.8)
    with pytest.raises(TypeError, match='depth_of_cut'):
        LatheCuttingParams(1200.0, 0.25, 2.0, 0.5 * mm, 2.0 * mm, 2.0 * mm)
    with pytest.raises(TypeError, match='stock_diameter'):
        generate_od_turning_toolpath([(20.0, 0.0), (20.0, -20.0)], 40.0, tool, params)
    with pytest.raises(TypeError, match='major_diameter'):
        generate_lathe_threading_gcode(20.0, 2.5 * mm, 30.0 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        generate_lathe_threading_gcode(20.0 * degree, 2.5 * mm, 30.0 * mm)

    # Profile diameter exceeding stock diameter is refused
    with pytest.raises(ValueError, match='stock_diameter'):
        generate_od_turning_toolpath([(45.0, 0.0), (45.0, -20.0)], 40.0 * mm, tool, params)
    # Non-monotonic Z (+Z direction) is refused
    with pytest.raises(ValueError, match='non-increasing'):
        generate_od_turning_toolpath([(20.0, -20.0), (20.0, 0.0)], 40.0 * mm, tool, params)
    # Invalid tool kind
    with pytest.raises(ValueError, match='kind'):
        LatheTool(kind='boring_laser', nose_radius=0.4 * mm)
