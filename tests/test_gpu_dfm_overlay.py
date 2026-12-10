"""Tests for DFM 3D viewport face-color overlay and fast LBVH render-benchmark wiring."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.analysis.dfm import (
    DFMDraftFace,
    DFMDraftResult,
    DFMReport,
    InternalCornerIssue,
    InternalCornersResult,
    WallThicknessFace,
    WallThicknessResult,
)
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.ui.dfm_overlay import (
    DFM_SEVERITY_COLORS,
    DFMFaceColor,
    DFMOverlayState,
    apply_dfm_overlay_to_display_state,
    build_dfm_overlay,
)
from kenforma.units import UnitSystem, mm
from scripts.run_lbvh_fast_benchmark import benchmark_lbvh_fast


def test_build_dfm_overlay_severity_priority_and_display_state():
    report = DFMReport(
        draft=DFMDraftResult(
            pull_direction=(0.0, 0.0, 1.0),
            min_draft_angle_deg=2.0,
            faces=(
                DFMDraftFace(0, 'negative', -5.0, -3.0, 100.0),
                DFMDraftFace(1, 'neutral', 0.0, 0.0, 80.0),
                DFMDraftFace(2, 'positive', 4.0, 5.0, 120.0),
                DFMDraftFace(3, 'planar_cap', 90.0, 90.0, 200.0),
            ),
            positive_faces=1,
            negative_faces=1,
            neutral_faces=1,
            planar_cap_faces=1,
        ),
        wall_thickness=WallThicknessResult(
            min_thickness_limit_mm=1.5,
            max_thickness_limit_mm=10.0,
            global_min_mm=0.8,
            global_max_mm=6.0,
            faces=(
                WallThicknessFace(0, 0.8, 1.2, 5, 'thin'),   # negative_draft wins priority over thin_wall
                WallThicknessFace(2, 0.9, 1.1, 5, 'thin'),   # thin_wall overrides positive draft
                WallThicknessFace(3, 5.0, 6.0, 5, None),     # pass
            ),
            thin_wall_faces=2,
            thick_wall_faces=0,
        ),
        internal_corners=InternalCornersResult(
            min_radius_limit_mm=1.0,
            issues=(InternalCornerIssue('concave_fillet_face', 1, 0.25, 90.0, (5.0, 5.0, 2.0)),),
        ),
    )

    overlay = build_dfm_overlay(report, face_names={0: 'Housing.undercut', 3: 'Housing.top'})
    assert isinstance(overlay, DFMOverlayState)
    assert overlay.ok is False
    assert overlay.total_faces == 4
    assert overlay.flagged_faces == 3
    assert overlay.sharp_corner_count == 1
    assert isinstance(overlay.faces['Housing.undercut'], DFMFaceColor)
    assert overlay.faces['Housing.undercut'].category == 'negative_draft'
    assert len(overlay.faces['Housing.undercut'].reasons) == 2
    assert overlay.faces['face_1'].category == 'sharp_internal_corner'
    assert overlay.faces['face_2'].category == 'thin_wall'
    assert overlay.faces['Housing.top'].category == 'pass'
    assert overlay.faces['Housing.top'].rgba == DFM_SEVERITY_COLORS['pass']

    part = Part(name='housing', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def h_sk(s):
        s.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 20 * mm), (0 * mm, 20 * mm)], name='p')
        return s

    part.extrude(h_sk, depth=10 * mm, name='Housing')
    ds, overlay2 = apply_dfm_overlay_to_display_state(part, report, name='DFM_Overlay', face_names={0: 'Housing.undercut'})
    assert ds.name == 'DFM_Overlay'
    assert ds.color['Housing'] == pytest.approx(overlay2.faces['Housing.undercut'].rgba[:3])
    payload = json.loads(json.dumps(overlay.to_dict()))
    assert payload['flagged_faces'] == 3


@pytest.mark.occ
def test_occ_end_to_end_dfm_report_to_overlay_and_display_state():
    from kenforma.analysis.dfm import run_dfm_report

    part = Part(name='block', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def sk(s):
        s.polyline([(0 * mm, 0 * mm), (30 * mm, 0 * mm), (30 * mm, 30 * mm), (0 * mm, 30 * mm)], name='p')
        return s

    part.extrude(sk, depth=15 * mm, name='Block')
    report = run_dfm_report(part)
    ds, overlay = apply_dfm_overlay_to_display_state(part, report, name='DFM_Check')
    assert ds.name == 'DFM_Check'
    assert overlay.total_faces >= 6
    assert 'Block' in ds.color
    assert len(overlay.to_rgba_map()) == overlay.total_faces


def test_benchmark_lbvh_fast_smoke():
    res = benchmark_lbvh_fast(512, prefer_native=True)
    assert res['n_instances'] == 512
    assert res['n_nodes'] == 2 * 512 - 1
    assert res['backend'] in ('native', 'cpp_openmp', 'numpy')
    assert res['elapsed_ms'] >= 0.0


def test_zero_occ_pyqt6_opengl_imports_in_fresh_subprocess():
    code = (
        'import sys\n'
        'from kenforma.ui.dfm_overlay import DFMFaceColor, DFMOverlayLegendEntry, '
        'DFMOverlayState, build_dfm_overlay, apply_dfm_overlay_to_display_state\n'
        'forbidden = ("OCC", "PyQt6", "OpenGL")\n'
        'bad = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]\n'
        'assert not bad, f"forbidden imports loaded: {bad}"\n'
        'print("ZERO_OCC_QT_GL_OK")\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert 'ZERO_OCC_QT_GL_OK' in proc.stdout
