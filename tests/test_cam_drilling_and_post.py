"""Tests for Sprint 17 Track 2: CAM v2 Drilling, Helical Entry & Post-Processors.

Covers:
- Canned drilling cycles: ``G81`` (standard), ``G83`` (peck), ``G84`` (rigid tap)
- Nearest-neighbor hole ordering optimization & G84 pitch-synced feed refusal
- Helical XY+Z ramp entry + bottom cleanup pass + gouge-free verification
- Multi-controller post-processors (Fanuc, Haas, LinuxCNC native ``G83`` vs
  GRBL automatic linear expansion)
- Strict Pint ``TypeError`` refusals & fresh-subprocess zero-OCC import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.cam import (
    CuttingParams,
    DrillingOperation,
    DrillTool,
    EndMillTool,
    HoleOpSpec,
    compute_cycle_time_s,
    emit_post_gcode,
    generate_drilling_toolpath,
    generate_helical_ramp_entry,
    verify_gouge_free,
)
from kenforma.units import mm


def _drill() -> DrillTool:
    return DrillTool(diameter=5.0 * mm, flute_length=30.0 * mm, point_angle_deg=118.0, tool_number=3)


class TestCamDrillingAndPost:
    """Canned cycles, helical entry, and multi-controller post-processor tests."""

    def test_standard_peck_and_tap_cycles_and_nearest_neighbor(self):
        holes = [
            HoleOpSpec('peck', (0 * mm, 0 * mm), 0 * mm, -15 * mm, 2 * mm, peck_depth=5 * mm),
            HoleOpSpec('standard', (100 * mm, 0 * mm), 0 * mm, -10 * mm, 2 * mm),
            HoleOpSpec('peck', (10 * mm, 0 * mm), 0 * mm, -15 * mm, 2 * mm, peck_depth=5 * mm),
        ]
        op = generate_drilling_toolpath(
            holes, _drill(), spindle_rpm=3000.0, feed_rate_mm_min=240.0,
            clearance_z=15.0 * mm, optimize_order=True, name='BoltHoles',
        )
        assert isinstance(op, DrillingOperation)
        # Nearest-neighbor visits (0,0) -> (10,0) -> (100,0)
        assert [h.x_mm for h in op.holes] == [0.0, 10.0, 100.0]
        assert op.cycle_time_s > 0.0
        assert verify_gouge_free(op, -15.0 * mm) is True
        assert verify_gouge_free(op, -14.0 * mm) is False

        # Rigid tapping G84: 1000 RPM * 1.25 mm pitch = 1250 mm/min
        tap_hole = [
            HoleOpSpec('tap', (20 * mm, 20 * mm), 0 * mm, -12 * mm, 3 * mm, thread_pitch=1.25 * mm)
        ]
        tap_op = generate_drilling_toolpath(
            tap_hole, _drill(), spindle_rpm=1000.0, feed_rate_mm_min=1250.0,
            clearance_z=10.0 * mm, name='M8Tap',
        )
        assert tap_op.holes[0].gcode_cycle == 'G84'
        # Wrong tapping feed must be refused
        with pytest.raises(ValueError, match='G84 rigid tapping'):
            generate_drilling_toolpath(
                tap_hole, _drill(), spindle_rpm=1000.0, feed_rate_mm_min=500.0,
                clearance_z=10.0 * mm,
            )

    def test_multi_controller_post_fanuc_haas_linuxcnc_vs_grbl_expansion(self):
        holes = [
            HoleOpSpec('peck', (10 * mm, 20 * mm), 0 * mm, -12 * mm, 2 * mm, peck_depth=4 * mm),
            HoleOpSpec('standard', (30 * mm, 20 * mm), 0 * mm, -8 * mm, 2 * mm),
        ]
        op = generate_drilling_toolpath(
            holes, _drill(), spindle_rpm=2500.0, feed_rate_mm_min=200.0,
            clearance_z=15.0 * mm, name='PlateDrills',
        )

        fanuc = emit_post_gcode(op, profile='fanuc', program_number=1001, work_offset='G54')
        assert fanuc.startswith('%\nO1001\nG21 G90 G17 G54\n')
        assert 'T3 M06' in fanuc and 'G43 H3' in fanuc
        assert 'G98 G83 ' in fanuc and 'G98 G81 ' in fanuc and 'G80' in fanuc
        assert fanuc.endswith('M05\nM30\n%\n')

        haas = emit_post_gcode(op, profile='haas', program_number=42, work_offset='G55')
        assert 'O00042' in haas and 'G55' in haas and 'G98 G83 ' in haas

        linuxcnc = emit_post_gcode(op, profile='linuxcnc', program_number=1001)
        assert '(O1001)' in linuxcnc and 'G98 G83 ' in linuxcnc and linuxcnc.endswith('M05\nM2\n%\n')

        grbl = emit_post_gcode(op, profile='grbl', program_number=1001)
        assert '%' not in grbl
        assert 'G43' not in grbl and 'M06' not in grbl
        assert 'G83' not in grbl and 'G81' not in grbl
        assert 'G01 ' in grbl and 'G00 ' in grbl

    def test_helical_ramp_entry_geometry_and_gouge_free(self):
        tool = EndMillTool('flat', 6.0 * mm, 20.0 * mm, flutes=3, tool_number=4)
        params = CuttingParams(
            spindle_rpm=10000.0,
            feed_rate_mm_min=800.0,
            plunge_rate_mm_min=200.0,
            stepdown=2.0 * mm,
            stepover_ratio=0.5,
            clearance_z=12.0 * mm,
        )
        op = generate_helical_ramp_entry(
            center_xy=(15.0 * mm, 25.0 * mm),
            bore_diameter=14.0 * mm,
            top_z=0.0 * mm,
            target_z=-6.0 * mm,
            tool=tool,
            params=params,
            helix_pitch=2.0 * mm,
            segments_per_turn=24,
        )
        assert op.kind == 'helical_entry'
        # Expected helix radius = (14 - 6) / 2 = 4.0 mm
        lin = [m for m in op.moves if m.kind == 'linear']
        radii = [math.hypot(m.x_mm - 15.0, m.y_mm - 25.0) for m in lin[:-1]]
        assert all(math.isclose(r, 4.0, abs_tol=1e-5) for r in radii)
        assert math.isclose(min(m.z_mm for m in lin), -6.0, abs_tol=1e-6)
        assert verify_gouge_free(op, -6.0 * mm) is True
        assert verify_gouge_free(op, -5.5 * mm) is False
        assert compute_cycle_time_s(op) > 0.5

    def test_pint_and_validation_refusals(self):
        with pytest.raises(TypeError):
            DrillTool(5.0, 30.0 * mm)
        with pytest.raises(TypeError):
            HoleOpSpec('standard', (0.0, 0 * mm), 0 * mm, -5 * mm, 2 * mm)
        with pytest.raises(ValueError, match='peck_depth'):
            HoleOpSpec('peck', (0 * mm, 0 * mm), 0 * mm, -5 * mm, 2 * mm)
        with pytest.raises(ValueError, match='thread_pitch'):
            HoleOpSpec('tap', (0 * mm, 0 * mm), 0 * mm, -5 * mm, 2 * mm)
        tool = EndMillTool('flat', 10.0 * mm, 20.0 * mm)
        params = CuttingParams(8000, 600, 200, 2 * mm, 0.5, 10 * mm)
        with pytest.raises(ValueError, match='bore_diameter'):
            generate_helical_ramp_entry(
                (0 * mm, 0 * mm), 8.0 * mm, 0 * mm, -4 * mm, tool, params, 1.0 * mm
            )


def test_fresh_subprocess_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.cam import DrillTool, HoleOpSpec, emit_post_gcode, '
        'generate_drilling_toolpath, generate_helical_ramp_entry\n'
        'occ_loaded = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.")]\n'
        'assert not occ_loaded, f"Unexpected OCC imports: {occ_loaded}"\n'
        'print("ZERO_OCC_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_OK' in proc.stdout
