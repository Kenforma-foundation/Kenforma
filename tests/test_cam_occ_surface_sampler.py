"""Tests for CAM v4: Real OCC B-Rep heightfield sampler & solid-to-G-code pipeline."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.cam.occ_surface_sampler import (
    HeightfieldSample,
    OCCCamPipelineResult,
    _rasterize_triangles_heightfield,
    generate_gcode_from_occ_shape,
    sample_occ_shape_heightfield,
)
from kenforma.cam.toolpath import CuttingParams, EndMillTool
from kenforma.units import mm


# ---------------------------------------------------------------------------
# Plain (non-OCC) tests
# ---------------------------------------------------------------------------


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.cam.occ_surface_sampler pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.cam.occ_surface_sampler as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "sample_occ_shape_heightfield")\n'
        'assert hasattr(m, "generate_gcode_from_occ_shape")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_invalid_inputs_refused_without_occ() -> None:
    """None shape, invalid grid sizes, and bad deflection raise ValueError."""
    with pytest.raises(ValueError, match='shape'):
        sample_occ_shape_heightfield(None)
    with pytest.raises(ValueError, match='nx'):
        sample_occ_shape_heightfield(object(), nx=1, ny=5)
    with pytest.raises(ValueError, match='ny'):
        sample_occ_shape_heightfield(object(), nx=5, ny=1)
    with pytest.raises(ValueError, match='nx'):
        sample_occ_shape_heightfield(object(), nx=True, ny=5)
    with pytest.raises(ValueError, match='linear_deflection_mm'):
        sample_occ_shape_heightfield(object(), nx=5, ny=5, linear_deflection_mm=0.0)
    with pytest.raises(ValueError, match='linear_deflection_mm'):
        sample_occ_shape_heightfield(object(), nx=5, ny=5, linear_deflection_mm=float('nan'))


def test_barycentric_heightfield_upper_envelope_and_floor_fallback() -> None:
    """Pure-NumPy rasterizer picks Z_max across overlapping triangles & falls back to floor."""
    # Lower square covering [0, 10] x [0, 10] at z = 5.0, upper triangle covering
    # (0,0)-(10,0)-(0,10) at z = 12.0, plus a vertical degenerate triangle.
    tris = np.array(
        [
            [[0.0, 0.0, 5.0], [10.0, 0.0, 5.0], [10.0, 10.0, 5.0]],
            [[0.0, 0.0, 5.0], [10.0, 10.0, 5.0], [0.0, 10.0, 5.0]],
            [[0.0, 0.0, 12.0], [10.0, 0.0, 12.0], [0.0, 10.0, 12.0]],
            [[0.0, 0.0, 0.0], [0.0, 0.0, 20.0], [10.0, 0.0, 20.0]],  # vertical
        ],
        dtype=float,
    )
    xs = np.array([2.0, 8.0, 15.0])
    ys = np.array([2.0, 8.0])
    zg = _rasterize_triangles_heightfield(tris, xs, ys, z_floor_mm=0.0)
    assert zg.shape == (2, 3)
    # (2, 2) is inside upper z=12 triangle
    assert zg[0, 0] == pytest.approx(12.0)
    # (8, 8) is only inside lower z=5 square
    assert zg[1, 1] == pytest.approx(5.0)
    # (15, 2) is outside all triangles -> floor fallback 0.0
    assert zg[0, 2] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Real OCC B-Rep tests
# ---------------------------------------------------------------------------


def _make_stepped_occ_solid():
    """Build a 40x40x10 mm base fused with a centered 16x16x10 mm raised boss (z_max=20)."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 40.0, 10.0).Shape()
    boss = BRepPrimAPI_MakeBox(gp_Pnt(12.0, 12.0, 10.0), 16.0, 16.0, 10.0).Shape()
    fused = BRepAlgoAPI_Fuse(base, boss)
    fused.Build()
    assert fused.IsDone()
    return fused.Shape()


@pytest.mark.occ
def test_occ_stepped_solid_heightfield_and_gcode_pipeline() -> None:
    """OCC stepped solid -> exact heightfield (z_max=20, step=10) -> gouge-free ISO G-code."""
    solid = _make_stepped_occ_solid()

    hf = sample_occ_shape_heightfield(solid, nx=21, ny=21, linear_deflection_mm=0.2)
    assert isinstance(hf, HeightfieldSample)
    assert hf.z_grid.shape == (21, 21)
    assert hf.triangle_count >= 12
    assert hf.z_max_mm == pytest.approx(20.0, abs=1e-4)
    # Center (20, 20) sits on top of the raised boss at z=20.0
    assert hf.z_grid[10, 10] == pytest.approx(20.0, abs=1e-4)
    # Corner (2, 2) sits on the lower step at z=10.0
    assert hf.z_grid[1, 1] == pytest.approx(10.0, abs=1e-4)
    # Step height difference is exact 10.0 mm
    assert (hf.z_grid[10, 10] - hf.z_grid[1, 1]) == pytest.approx(10.0, abs=1e-4)
    assert '"z_max_mm": 20.0' in json.dumps(hf.to_dict())

    ball_tool = EndMillTool(
        tool_type='ball',
        diameter=6.0 * mm,
        flute_length=25.0 * mm,
    )
    params = CuttingParams(
        spindle_rpm=10000.0,
        feed_rate_mm_min=800.0,
        plunge_rate_mm_min=200.0,
        stepdown=2.0 * mm,
        stepover_ratio=0.4,
        clearance_z=30.0 * mm,
    )

    pipe = generate_gcode_from_occ_shape(
        solid,
        ball_tool=ball_tool,
        params=params,
        target_scallop_height=0.25 * mm,
        nx=21,
        ny=21,
        raster_axis='x',
    )
    assert isinstance(pipe, OCCCamPipelineResult)
    assert pipe.cycle_time_s > 0.0
    assert pipe.move_count > 10
    assert 'G21' in pipe.gcode
    assert 'G90' in pipe.gcode
    assert 'G01' in pipe.gcode
    assert 'M30' in pipe.gcode
    assert '"has_gcode": true' in json.dumps(pipe.to_dict())

    # Gouge-free check: every cutting move Z must be >= true solid height at (x, y)
    for mv in pipe.finishing_result.operation.moves:
        if mv.kind == 'G01' and mv.x_mm is not None and mv.y_mm is not None and mv.z_mm is not None:
            on_boss = (12.0 <= mv.x_mm <= 28.0) and (12.0 <= mv.y_mm <= 28.0)
            true_z = 20.0 if on_boss else 10.0
            assert mv.z_mm >= true_z - 1e-4, (
                f'Gouge at ({mv.x_mm:.2f}, {mv.y_mm:.2f}): tool Z={mv.z_mm:.3f} < {true_z}'
            )


@pytest.mark.occ
def test_occ_stepped_solid_raster_y_axis_and_null_shape_refusal() -> None:
    """Verify Y-axis raster pass and null TopoDS_Shape refusal."""
    from OCC.Core.TopoDS import TopoDS_Shape

    with pytest.raises(ValueError, match='null'):
        sample_occ_shape_heightfield(TopoDS_Shape())

    solid = _make_stepped_occ_solid()
    ball_tool = EndMillTool(tool_type='ball', diameter=8.0 * mm, flute_length=30.0 * mm)
    params = CuttingParams(
        spindle_rpm=8000.0,
        feed_rate_mm_min=600.0,
        plunge_rate_mm_min=150.0,
        stepdown=2.0 * mm,
        stepover_ratio=0.5,
        clearance_z=30.0 * mm,
    )
    pipe = generate_gcode_from_occ_shape(
        solid,
        ball_tool=ball_tool,
        params=params,
        target_scallop_height=0.5 * mm,
        nx=11,
        ny=11,
        raster_axis='y',
    )
    assert pipe.move_count > 5
    assert 'G01' in pipe.gcode
    assert 'M30' in pipe.gcode
