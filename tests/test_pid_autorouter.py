"""Tests for orthogonal/45-deg A* obstacle-avoiding P&ID pipe auto-router (Sprint 115 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.routing.pid_autorouter import (
    KeepoutBox3D,
    PidPipeRunSpec,
    autoroute_pid_netlist,
)


def test_pid_autorouter_avoids_obstacle_and_applies_gravity_slope() -> None:
    obstacle = KeepoutBox3D('PumpSkid', (150.0, -80.0, -80.0), (350.0, 80.0, 80.0))
    runs = [
        PidPipeRunSpec(
            line_id='L-101-PROCESS',
            start_xyz_mm=(0.0, 0.0, 0.0),
            end_xyz_mm=(500.0, 0.0, 0.0),
            pipe_od_mm=48.3,
            clearance_mm=15.0,
            gravity_slope_pct=1.0,
            allow_45_deg=True,
            grid_step_mm=50.0,
        ),
        PidPipeRunSpec(
            line_id='L-102-DRAIN',
            start_xyz_mm=(0.0, 200.0, 0.0),
            end_xyz_mm=(400.0, 200.0, 0.0),
            gravity_slope_pct=2.0,
            grid_step_mm=50.0,
        ),
    ]
    rep = autoroute_pid_netlist(runs, [obstacle])
    assert rep.n_lines == 2
    assert rep.all_clear is True
    # L-101 must detour around the PumpSkid obstacle -> length > 500 mm and >= 2 bends
    r0 = rep.runs[0]
    assert r0.total_length_mm > 520.0
    assert r0.n_bends >= 2
    assert r0.gravity_drop_mm > 5.0
    # L-102 has clear straight shot -> 0 bends and exact 2% slope drop (8 mm over 400 mm)
    r1 = rep.runs[1]
    assert r1.n_bends == 0
    assert r1.gravity_drop_mm == pytest.approx(8.0)
    assert len(rep.spool_bom) == 2


def test_pid_autorouter_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.routing.pid_autorouter import PidPipeRunSpec, autoroute_pid_netlist\n'
        'r = autoroute_pid_netlist([PidPipeRunSpec("L1", (0,0,0), (200,0,0))])\n'
        'assert r.all_clear\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
