"""Tests for Phase 4 Automated DFM & CAM Analysis Engine (kenforma.analysis.dfm).

Covers:
- Plain-tier unit tests (no OCC required): Pint Quantity validation, invalid
  pull-direction / parameter refusal, DFMReport deterministic JSON output,
  and zero-OCC import guard.
- Real OpenCASCADE 8.0.1.2 tests (``@pytest.mark.occ``):
  - Vertical box (neutral_draft walls) vs. drafted frustum (positive_draft)
    vs. inverted frustum / undercut stepped bracket (negative_draft).
  - Thin-walled shell (thin_wall violation) vs. thick block (thick_wall / pass).
  - Sharp internal L-bracket corner (sharp_internal_edge) vs. filleted internal
    corner (passes when fillet R >= min_radius; flagged when R < min_radius).
  - End-to-end ``run_dfm_report(part)`` on a Kenforma ``Part`` with JSON output.
"""

from __future__ import annotations

import json
import sys

import pytest

from kenforma.analysis.dfm import (
    DFMDraftFace,
    DFMDraftResult,
    DFMReport,
    InternalCornersResult,
    WallThicknessResult,
    analyze_draft,
    analyze_internal_corners,
    analyze_wall_thickness,
    run_dfm_report,
)
from kenforma.units import degree, mm


# ---------------------------------------------------------------------------
# Plain-tier unit tests
# ---------------------------------------------------------------------------


def test_dfm_validation_and_pint_quantity_enforcement() -> None:
    with pytest.raises(TypeError, match='angle Quantity'):
        analyze_draft(object(), min_draft_angle=2.0)
    with pytest.raises(ValueError, match='non-zero'):
        analyze_draft(object(), pull_direction=(0.0, 0.0, 0.0), min_draft_angle=1.0 * degree)
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_wall_thickness(object(), min_thickness=1.0)
    with pytest.raises(ValueError, match='exceed min_thickness'):
        analyze_wall_thickness(object(), min_thickness=3.0 * mm, max_thickness=2.0 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_internal_corners(object(), min_radius=1.0)
    with pytest.raises(ValueError, match='not be None'):
        run_dfm_report(None)


def test_dfm_report_to_dict_is_deterministic_json() -> None:
    draft = DFMDraftResult(
        pull_direction=(0.0, 0.0, 1.0),
        min_draft_angle_deg=2.0,
        faces=(DFMDraftFace(0, 'positive_draft', 5.0, 5.0, 100.0),),
        positive_faces=(0,),
        negative_faces=(),
        neutral_faces=(),
        planar_cap_faces=(),
    )
    wt = WallThicknessResult(1.0, 10.0, 3.0, 5.0, (), (), ())
    ic = InternalCornersResult(1.0, ())
    report = DFMReport(draft=draft, wall_thickness=wt, internal_corners=ic)

    assert report.passed is True
    payload = report.to_dict()
    assert payload['schema_version'] == 1
    assert payload['passed'] is True
    assert json.dumps(payload, sort_keys=True) == json.dumps(report.to_dict(), sort_keys=True)


def test_dfm_imports_cleanly_without_occ(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, 'OCC', None)
    monkeypatch.setitem(sys.modules, 'OCC.Core', None)
    import kenforma.analysis as analysis_pkg
    assert hasattr(analysis_pkg, 'run_dfm_report')
    assert hasattr(analysis_pkg, 'analyze_wall_thickness')
    assert hasattr(analysis_pkg, 'analyze_internal_corners')
    assert hasattr(analysis_pkg, 'analyze_dfm_draft')


# ---------------------------------------------------------------------------
# Real OpenCASCADE 8.0.1.2 tests (@pytest.mark.occ)
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_draft_vertical_box_vs_drafted_frustum_vs_undercut() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone

    # 1. Vertical box: 2 planar caps + 4 neutral (0 deg) vertical walls.
    box = BRepPrimAPI_MakeBox(20.0, 20.0, 10.0).Shape()
    d_box = analyze_draft(box, pull_direction=(0.0, 0.0, 1.0), min_draft_angle=1.0 * degree)
    assert len(d_box.planar_cap_faces) == 2
    assert len(d_box.neutral_faces) == 4
    assert len(d_box.negative_faces) == 0
    assert d_box.passed is False

    # 2. Tapered frustum wider at bottom (R1=12 -> R2=8, H=20): positive draft (~11.3 deg).
    frustum = BRepPrimAPI_MakeCone(12.0, 8.0, 20.0).Shape()
    d_pos = analyze_draft(frustum, pull_direction=(0.0, 0.0, 1.0), min_draft_angle=2.0 * degree)
    assert len(d_pos.positive_faces) == 1
    assert len(d_pos.negative_faces) == 0
    assert len(d_pos.neutral_faces) == 0
    assert d_pos.passed is True

    # 3. Inverted frustum (narrower at bottom R1=8 -> R2=12): negative draft / undercut!
    undercut = BRepPrimAPI_MakeCone(8.0, 12.0, 20.0).Shape()
    d_neg = analyze_draft(undercut, pull_direction=(0.0, 0.0, 1.0), min_draft_angle=2.0 * degree)
    assert len(d_neg.negative_faces) == 1
    assert d_neg.passed is False


@pytest.mark.occ
def test_occ_wall_thickness_thin_vs_thick() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    # 1. Thick block (20 x 20 x 10 mm): min thickness = 10 mm.
    thick = BRepPrimAPI_MakeBox(20.0, 20.0, 10.0).Shape()
    wt_thick = analyze_wall_thickness(thick, min_thickness=2.0 * mm, max_thickness=15.0 * mm)
    assert wt_thick.global_min_mm == pytest.approx(10.0, abs=0.05)
    assert len(wt_thick.thin_wall_faces) == 0
    assert len(wt_thick.thick_wall_faces) >= 2  # 20 mm > 15 mm max_thickness
    assert wt_thick.passed is False

    wt_ok = analyze_wall_thickness(thick, min_thickness=2.0 * mm, max_thickness=25.0 * mm)
    assert wt_ok.passed is True

    # 2. Thin-walled hollow shell (wall thickness = 0.6 mm < 1.0 mm limit).
    outer = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(20.0, 20.0, 20.0)).Shape()
    inner = BRepPrimAPI_MakeBox(gp_Pnt(0.6, 0.6, 0.6), gp_Pnt(19.4, 19.4, 25.0)).Shape()
    thin_shell = BRepAlgoAPI_Cut(outer, inner).Shape()
    wt_thin = analyze_wall_thickness(thin_shell, min_thickness=1.0 * mm)
    assert wt_thin.global_min_mm is not None and wt_thin.global_min_mm == pytest.approx(0.6, abs=0.05)
    assert len(wt_thin.thin_wall_faces) >= 5
    assert wt_thin.passed is False


@pytest.mark.occ
def test_occ_internal_corners_sharp_vs_filleted() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    # Convex box has ZERO internal corners.
    box = BRepPrimAPI_MakeBox(20.0, 20.0, 20.0).Shape()
    ic_box = analyze_internal_corners(box, min_radius=1.0 * mm)
    assert ic_box.passed is True

    # L-bracket with sharp 90-deg internal corner along x=10, z=10.
    base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(30.0, 20.0, 10.0)).Shape()
    wall = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 10.0), gp_Pnt(10.0, 20.0, 30.0)).Shape()
    l_bracket = BRepAlgoAPI_Fuse(base, wall).Shape()

    ic_sharp = analyze_internal_corners(l_bracket, min_radius=1.0 * mm)
    assert ic_sharp.passed is False
    assert any(i.kind == 'sharp_internal_edge' for i in ic_sharp.issues)

    # Fillet that internal edge with R = 2.0 mm -> passes min_radius=1.0 mm, fails min_radius=3.0 mm.
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    fillet = BRepFilletAPI_MakeFillet(l_bracket)
    exp = TopExp_Explorer(l_bracket, TopAbs_EDGE)
    while exp.More():
        e = topods.Edge(exp.Current())
        c = BRepAdaptor_Curve(e)
        pm = c.Value(0.5 * (c.FirstParameter() + c.LastParameter()))
        if abs(pm.X() - 10.0) < 0.1 and abs(pm.Z() - 10.0) < 0.1:
            fillet.Add(2.0, e)
        exp.Next()
    fillet.Build()
    assert fillet.IsDone()
    filleted = fillet.Shape()

    ic_pass = analyze_internal_corners(filleted, min_radius=1.0 * mm)
    assert ic_pass.passed is True

    ic_undersized = analyze_internal_corners(filleted, min_radius=3.0 * mm)
    assert ic_undersized.passed is False
    assert any(i.kind == 'undersized_internal_fillet' for i in ic_undersized.issues)


@pytest.mark.occ
def test_occ_run_dfm_report_on_kenforma_part() -> None:
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem

    part = Part(
        name='dfm_block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def prof(sk):
        sk.polyline(
            [(0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm), (20.0 * mm, 20.0 * mm), (0.0 * mm, 20.0 * mm)],
            name='rect',
        )
        return sk

    part.extrude(prof, depth=10.0 * mm, name='Block')
    report = run_dfm_report(part, min_draft_angle=1.0 * degree, min_thickness=2.0 * mm, min_internal_radius=1.0 * mm)
    data = report.to_dict()

    assert data['schema_version'] == 1
    assert data['wall_thickness']['passed'] is True
    assert data['internal_corners']['passed'] is True
    assert data['draft']['neutral_count'] == 4
    assert data['passed'] is False
