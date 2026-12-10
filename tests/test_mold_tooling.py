"""Tests for pure-Python + NumPy mold & tooling engine (kenforma.mold)."""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.mold import (
    DraftAnalysisResult,
    DraftClassification,
    FaceDraftReport,
    MoldBlockSpec,
    MoldEdge,
    MoldFace,
    PartingLineResult,
    ToolingSplitResult,
    analyze_draft,
    compute_tooling_split,
    extract_parting_line,
)
from kenforma.units import degree, inch, mm


def _drafted_housing_faces_and_edges(draft_deg: float = 3.0):
    """Build a 40x30x20 mm tapered housing with +draft_deg side walls and parting line at z=0."""
    rad = math.radians(draft_deg)
    c, s = math.cos(rad), math.sin(rad)
    faces = [
        MoldFace('top', (0.0, 0.0, 1.0), area_mm2=1200.0),
        MoldFace('bottom', (0.0, 0.0, -1.0), area_mm2=1200.0),
        MoldFace('side_px', (c, 0.0, s), area_mm2=600.0),
        MoldFace('side_nx', (-c, 0.0, s), area_mm2=600.0),
        MoldFace('side_py', (0.0, c, s), area_mm2=800.0),
        MoldFace('side_ny', (0.0, -c, s), area_mm2=800.0),
    ]
    # Bottom perimeter at z=0 separates drafted cavity side walls (+pull) from core bottom (-pull)
    edges = [
        MoldEdge('e_south', 'side_ny', 'bottom', (0.0, 0.0, 0.0), (40.0, 0.0, 0.0)),
        MoldEdge('e_east', 'side_px', 'bottom', (40.0, 0.0, 0.0), (40.0, 30.0, 0.0)),
        MoldEdge('e_north', 'side_py', 'bottom', (40.0, 30.0, 0.0), (0.0, 30.0, 0.0)),
        MoldEdge('e_west', 'side_nx', 'bottom', (0.0, 30.0, 0.0), (0.0, 0.0, 0.0)),
        # Non-parting top edge (cavity-to-cavity)
        MoldEdge('e_top_south', 'side_ny', 'top', (1.0, 1.0, 20.0), (39.0, 1.0, 20.0)),
    ]
    return faces, edges


def test_analyze_draft_tapered_housing():
    faces, _ = _drafted_housing_faces_and_edges(draft_deg=3.0)
    res = analyze_draft(faces, pull_direction=(0.0, 0.0, 1.0), min_draft_angle=1.5 * degree)

    assert isinstance(res, DraftAnalysisResult)
    assert res.pull_direction == pytest.approx((0.0, 0.0, 1.0))
    assert set(res.positive_face_ids) == {'top', 'side_px', 'side_nx', 'side_py', 'side_ny'}
    assert res.negative_face_ids == ('bottom',)
    assert res.straddle_face_ids == ()
    assert res.neutral_face_ids == ()
    assert res.min_draft_deg == pytest.approx(-90.0, abs=1e-6)
    assert res.max_draft_deg == pytest.approx(90.0, abs=1e-6)

    by_id = {r.face_id: r for r in res.faces}
    assert isinstance(by_id['side_px'], FaceDraftReport)
    assert by_id['side_px'].classification is DraftClassification.POSITIVE_DRAFT
    assert by_id['side_px'].min_angle_deg == pytest.approx(3.0, abs=1e-5)
    assert by_id['side_px'].is_undercut is False
    assert by_id['bottom'].classification is DraftClassification.NEGATIVE_DRAFT
    assert by_id['bottom'].is_undercut is True

    payload = res.to_dict()
    assert payload['min_draft_angle_deg'] == pytest.approx(1.5)
    assert len(payload['faces']) == 6


def test_analyze_draft_undercut_straddle_and_neutral():
    rad5 = math.radians(5.0)
    rad03 = math.radians(0.3)
    faces = [
        # Negative-draft undercut lip (-5 deg)
        {'face_id': 'undercut_lip', 'normal': (math.cos(rad5), 0.0, -math.sin(rad5))},
        # Triangulated curved face straddling +5 deg to -5 deg
        {
            'face_id': 'curved_boss',
            'normals': np.array([
                [math.cos(rad5), 0.0, math.sin(rad5)],
                [1.0, 0.0, 0.0],
                [math.cos(rad5), 0.0, -math.sin(rad5)],
            ]),
        },
        # Near-vertical neutral wall (0.3 deg < 1.0 deg minimum)
        MoldFace('vertical_rib', (math.cos(rad03), 0.0, math.sin(rad03))),
        # Clean positive draft (+5 deg)
        MoldFace('outer_wall', (math.cos(rad5), 0.0, math.sin(rad5))),
    ]

    res = analyze_draft(faces, pull_direction=(0, 0, 2), min_draft_angle=1.0 * degree)
    assert res.positive_face_ids == ('outer_wall',)
    assert res.negative_face_ids == ('undercut_lip',)
    assert res.straddle_face_ids == ('curved_boss',)
    assert res.neutral_face_ids == ('vertical_rib',)
    assert set(res.undercut_face_ids) == {'undercut_lip', 'curved_boss'}
    assert res.has_undercuts is True


def test_extract_parting_line_closed_loop():
    faces, edges = _drafted_housing_faces_and_edges(draft_deg=3.0)
    pl = extract_parting_line(faces, edges, pull_direction=(0, 0, 1), min_draft_angle=1.0 * degree)

    assert isinstance(pl, PartingLineResult)
    assert pl.is_closed is True
    assert pl.open_endpoints == ()
    assert pl.open_gap_warnings == ()
    assert set(pl.parting_edge_ids) == {'e_south', 'e_east', 'e_north', 'e_west'}
    assert len(pl.loops) == 1
    assert len(pl.loops[0]) == 4
    assert pl.total_length_mm == pytest.approx(140.0, abs=1e-6)
    assert 'e_top_south' not in pl.parting_edge_ids

    data = pl.to_dict()
    assert data['is_closed'] is True
    assert data['total_length_mm'] == pytest.approx(140.0)


def test_extract_parting_line_open_gap_warning():
    faces, edges = _drafted_housing_faces_and_edges(draft_deg=3.0)
    # Drop the west edge -> open loop with 30 mm gap between (0, 0, 0) and (0, 30, 0)
    open_edges = [e for e in edges if e.edge_id != 'e_west']
    pl = extract_parting_line(faces, open_edges, pull_direction=(0, 0, 1), min_draft_angle=1.0 * degree)

    assert pl.is_closed is False
    assert len(pl.open_endpoints) == 2
    assert any('30.000 mm' in w for w in pl.open_gap_warnings)
    assert pl.total_length_mm == pytest.approx(110.0, abs=1e-6)


def test_extract_parting_line_pint_endpoints_and_no_parting_edges():
    faces = [MoldFace('top', (0.0, 0.0, 1.0)), MoldFace('side', (0.5, 0.0, 0.866))]
    edges = [
        {
            'edge_id': 'e0',
            'face_a': 'top',
            'face_b': 'side',
            'start': (0.0 * mm, 0.0 * mm, 10.0 * mm),
            'end': (20.0 * mm, 0.0 * mm, 10.0 * mm),
        }
    ]
    pl = extract_parting_line(faces, edges, pull_direction=(0, 0, 1), min_draft_angle=1.0 * degree)
    assert pl.is_closed is False
    assert pl.parting_edge_ids == ()
    assert any('No parting edges' in w for w in pl.open_gap_warnings)


def test_compute_tooling_split_z_pull_and_units():
    res = compute_tooling_split(
        bounds_min=(0.0 * mm, 0.0 * mm, -10.0 * mm),
        bounds_max=(40.0 * mm, 30.0 * mm, 20.0 * mm),
        parting_z=0.0 * mm,
        core_margin=15.0 * mm,
        cavity_margin=20.0 * mm,
        pull_direction=(0.0, 0.0, 1.0),
    )
    assert isinstance(res, ToolingSplitResult)
    assert isinstance(res.core_block, MoldBlockSpec)
    assert isinstance(res.cavity_block, MoldBlockSpec)

    # Lateral margin defaults to max(15, 20) = 20 mm -> X span = 80 mm, Y span = 70 mm
    assert res.core_block.size_mm == pytest.approx((80.0, 70.0, 25.0))
    assert res.cavity_block.size_mm == pytest.approx((80.0, 70.0, 40.0))
    assert res.shutoff_area_mm2 == pytest.approx(80.0 * 70.0)
    assert res.part_envelope_volume_mm3 == pytest.approx(40.0 * 30.0 * 30.0)
    assert res.total_mold_volume_mm3 == pytest.approx(
        res.core_block.volume_mm3 + res.cavity_block.volume_mm3
    )
    assert res.total_mold_volume_mm3 > res.part_envelope_volume_mm3
    assert 'Parting plane at 0.00 mm' in res.shutoff_summary

    # Verify inch conversion works seamlessly
    res_in = compute_tooling_split(
        bounds_min=(0.0 * inch, 0.0 * inch, 0.0 * inch),
        bounds_max=(2.0 * inch, 1.0 * inch, 1.0 * inch),
        parting_z=0.5 * inch,
        core_margin=0.5 * inch,
        cavity_margin=0.5 * inch,
    )
    assert res_in.parting_z_mm == pytest.approx(12.7, abs=1e-6)
    assert res_in.to_dict()['parting_z_mm'] == pytest.approx(12.7, abs=1e-5)


def test_compute_tooling_split_non_z_pull():
    res = compute_tooling_split(
        bounds_min=(0.0 * mm, 0.0 * mm, 0.0 * mm),
        bounds_max=(50.0 * mm, 20.0 * mm, 10.0 * mm),
        parting_z=25.0 * mm,
        core_margin=10.0 * mm,
        cavity_margin=10.0 * mm,
        pull_direction=(1.0, 0.0, 0.0),
    )
    assert res.pull_direction == pytest.approx((1.0, 0.0, 0.0))
    assert res.core_block.size_mm[2] == pytest.approx(35.0)
    assert res.cavity_block.size_mm[2] == pytest.approx(35.0)
    assert res.parting_plane_origin_mm == pytest.approx((25.0, 10.0, 5.0))


def test_pint_typeerror_and_valueerror_refusals():
    faces = [MoldFace('top', (0.0, 0.0, 1.0))]
    with pytest.raises(TypeError, match='angle Quantity'):
        analyze_draft(faces, min_draft_angle=2.0)  # bare float
    with pytest.raises(TypeError, match='angle Quantity'):
        analyze_draft(faces, min_draft_angle=2.0 * mm)  # wrong dimension

    with pytest.raises(TypeError, match='length Quantity'):
        compute_tooling_split(
            (0.0, 0.0, 0.0),
            (10.0 * mm, 10.0 * mm, 10.0 * mm),
            5.0 * mm,
            5.0 * mm,
            5.0 * mm,
        )
    with pytest.raises(TypeError, match='length Quantity'):
        compute_tooling_split(
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (10.0 * mm, 10.0 * mm, 10.0 * mm),
            5.0 * degree,  # angle instead of length
            5.0 * mm,
            5.0 * mm,
        )
    with pytest.raises(TypeError, match='length Quantity'):
        compute_tooling_split(
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (10.0 * mm, 10.0 * mm, 10.0 * mm),
            5.0 * mm,
            5.0,  # bare float
            5.0 * mm,
        )
    with pytest.raises(ValueError, match='outside part pull-axis span'):
        compute_tooling_split(
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (10.0 * mm, 10.0 * mm, 10.0 * mm),
            20.0 * mm,
            5.0 * mm,
            5.0 * mm,
        )
    with pytest.raises(ValueError, match='core_margin must be > 0'):
        compute_tooling_split(
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (10.0 * mm, 10.0 * mm, 10.0 * mm),
            5.0 * mm,
            0.0 * mm,
            5.0 * mm,
        )


def test_zero_occ_import_probe():
    code = (
        'import sys\n'
        'import kenforma.mold\n'
        'from kenforma.mold import analyze_draft, extract_parting_line, compute_tooling_split\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
