"""Tests for rapid-sketch, Make Path / Jog Line & 3D Sketch triad/relations (Sprint 108 Track 1)."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.sketch3d.sketch_workflow_parity import (
    RapidSketchSession,
    TriadHandle3D,
    build_sketch_path,
    evaluate_3d_relation,
    insert_jog_line,
)


def test_rapid_sketch_line_tangent_arc_and_make_path() -> None:
    sess = RapidSketchSession((0.0, 0.0))
    sess.add_line_to((40.0, 0.0))
    assert sess.toggle_tangent_arc() == 'tangent_arc'
    arc = sess.add_tangent_arc(radius_mm=10.0, sweep_deg=90.0)
    assert sess.mode == 'line'  # auto-returns to line mode
    assert arc.end_xy_mm[0] == pytest.approx(50.0)
    assert arc.end_xy_mm[1] == pytest.approx(10.0)
    sess.add_line_to((50.0, 35.0))

    path = build_sketch_path(sess.segments)
    assert path.n_segments == 3
    assert path.is_g1_continuous is True
    assert path.max_tangent_jump_deg < 1e-6
    assert path.total_length_mm == pytest.approx(40.0 + 5.0 * math.pi + 25.0)


def test_jog_line_and_3d_triad_and_relations() -> None:
    jog_pts = insert_jog_line((0.0, 0.0), (100.0, 0.0), jog_start_frac=0.3, jog_width_frac=0.4, jog_offset_mm=15.0)
    assert len(jog_pts) == 6
    assert jog_pts[2] == pytest.approx((30.0, 15.0))
    assert jog_pts[3] == pytest.approx((70.0, 15.0))

    triad = TriadHandle3D((0.0, 0.0, 0.0), 'XY')
    triad.drag_in_plane(10.0, 20.0)
    assert triad.position_mm == pytest.approx((10.0, 20.0, 0.0))
    assert triad.cycle_plane() == 'YZ'
    triad.drag_in_plane(5.0, 15.0)
    assert triad.position_mm == pytest.approx((10.0, 25.0, 15.0))

    assert evaluate_3d_relation('on_plane', [(5.0, 8.0, 0.0)]).satisfied is True
    assert evaluate_3d_relation('on_cylinder', [(25.0, 0.0, 10.0)], cylinder_radius_mm=25.0).satisfied is True
    assert evaluate_3d_relation('along_axis', [(0.0, 0.0, 0.0), (12.0, 0.0, 0.0)], axis_dir=(1.0, 0.0, 0.0)).satisfied is True
    assert evaluate_3d_relation('equal_length', [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 10.0, 0.0)]).satisfied is True
    assert evaluate_3d_relation('symmetric_plane', [(0.0, 0.0, 12.0), (0.0, 0.0, -12.0)]).satisfied is True


def test_sketch_workflow_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sketch3d.sketch_workflow_parity import RapidSketchSession\n'
        's = RapidSketchSession()\n'
        's.add_line_to((10.0, 0.0))\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
