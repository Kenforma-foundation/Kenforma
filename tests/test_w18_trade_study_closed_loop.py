"""Tests for Wave 18 PR 3/3: Closed-loop parametric Part trade studies & Pareto SVG export."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.ai.trade_study_runner import (
    ParametricTradeConstraints,
    TradeStudyRequirements,
    run_closed_loop_part_trade_study,
    run_trade_study,
)
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _build_parametric_bracket(
    *,
    width_mm: float,
    thickness_mm: float,
    material_kind: str = "aluminum",
) -> Part:
    mat_map = {
        "aluminum": Material.aluminum,
        "steel": Material.steel,
        "titanium": Material.titanium,
    }
    p = Part(
        name=f"Bracket_{material_kind}_{int(width_mm)}x{int(thickness_mm)}",
        units=UnitSystem("mm", "degree"),
        material=mat_map[material_kind](),
        registry=ColorRegistry(),
    )
    length_mm = 120.0
    z0 = 0.0 * mm

    @p.sketch(p.XY_plane)
    def body_sk(sk):
        sk.polyline(
            [
                (z0, z0),
                (length_mm * mm, z0),
                (length_mm * mm, width_mm * mm),
                (z0, width_mm * mm),
            ],
            name="outline",
        )
        return sk

    p.extrude(body_sk, depth=thickness_mm * mm, name="Body")
    return p


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    code = (
        "import sys; "
        "import kenforma.ai.trade_study_runner, kenforma.ai.closed_loop_trade_study; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden eager imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_closed_loop_parametric_part_trade_study_plain_tier() -> None:
    grid = [
        ("al_thin_fail", {"width_mm": 40.0, "thickness_mm": 6.0, "material_kind": "aluminum"}),
        ("al_med", {"width_mm": 50.0, "thickness_mm": 14.0, "material_kind": "aluminum"}),
        ("al_thick", {"width_mm": 60.0, "thickness_mm": 22.0, "material_kind": "aluminum"}),
        ("ti_med", {"width_mm": 45.0, "thickness_mm": 12.0, "material_kind": "titanium"}),
        ("steel_heavy", {"width_mm": 120.0, "thickness_mm": 35.0, "material_kind": "steel"}),
    ]
    constraints = ParametricTradeConstraints(
        min_safety_factor=1.5,
        max_mass_kg=1.0,
        require_dfm_pass=True,
        require_release_gate_pass=True,
        stage="CDR",
    )
    rep_a = run_closed_loop_part_trade_study(
        "Suspension Bracket Trade",
        _build_parametric_bracket,
        grid,
        constraints=constraints,
        use_occ=False,
        applied_load_n=2500.0,
    )
    rep_b = run_closed_loop_part_trade_study(
        "Suspension Bracket Trade",
        _build_parametric_bracket,
        grid,
        constraints=constraints,
        use_occ=False,
        applied_load_n=2500.0,
    )
    # Deterministic JSON & SVG output
    assert rep_a.to_json() == rep_b.to_json()
    svg_a = rep_a.to_pareto_svg()
    assert svg_a == rep_b.to_pareto_svg()
    root = ET.fromstring(svg_a)
    assert root.tag.endswith("svg")

    by_id = {r.candidate_id: r for r in rep_a.results}
    assert by_id["al_thin_fail"].feasible is False
    assert by_id["steel_heavy"].feasible is False
    assert len(rep_a.pareto_front) >= 1
    assert all(r.feasible and r.release_gate_passed and r.pareto_rank == 1 for r in rep_a.pareto_front)
    assert rep_a.recommended is not None
    assert rep_a.recommended.feasible is True

    parsed = json.loads(rep_a.to_json())
    assert parsed["recommended_id"] == rep_a.recommended.candidate_id
    assert len(parsed["results"]) == len(grid)


def test_analytic_trade_study_report_pareto_svg() -> None:
    req = TradeStudyRequirements(
        study_name="Analytic Gimbal Mount",
        applied_load_n=1800.0,
        span_mm=100.0,
        width_mm=50.0,
        thickness_mm=16.0,
    )
    rep = run_trade_study(req)
    svg = rep.to_pareto_svg()
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "Analytic Gimbal Mount" in svg


@pytest.mark.occ
def test_closed_loop_parametric_part_trade_study_live_occ() -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    grid = [
        ("al_12mm", {"width_mm": 50.0, "thickness_mm": 12.0, "material_kind": "aluminum"}),
        ("al_18mm", {"width_mm": 55.0, "thickness_mm": 18.0, "material_kind": "aluminum"}),
        ("ti_12mm", {"width_mm": 45.0, "thickness_mm": 12.0, "material_kind": "titanium"}),
    ]
    rep = run_closed_loop_part_trade_study(
        "Live OCC Bracket Trade",
        _build_parametric_bracket,
        grid,
        constraints=ParametricTradeConstraints(min_safety_factor=1.5, max_mass_kg=2.0),
        use_occ=True,
        applied_load_n=2000.0,
    )
    assert rep.use_occ is True
    assert len(rep.pareto_front) >= 1
    assert rep.recommended is not None
    assert rep.recommended.release_gate_passed is True
    assert ET.fromstring(rep.to_pareto_svg()).tag.endswith("svg")
