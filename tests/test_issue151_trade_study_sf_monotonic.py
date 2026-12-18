"""Tests for Issue #151: monotonic safety_factor & mass on deeper cut pockets + Pareto SVG ticks."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from kenforma.ai.trade_study_runner import (
    ParametricTradeConstraints,
    run_closed_loop_part_trade_study,
)
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _build_pocketed_upright(*, thickness_mm: float = 56.0, pocket_depth_mm: float = 12.0) -> Part:
    p = Part(
        name=f"Upright_t{int(thickness_mm)}_p{int(pocket_depth_mm)}",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XY_plane)
    def body_sk(sk):
        sk.polyline(
            [
                (-55.0 * mm, -110.0 * mm),
                (55.0 * mm, -110.0 * mm),
                (55.0 * mm, 110.0 * mm),
                (-55.0 * mm, 110.0 * mm),
            ],
            name="outline",
        )
        return sk

    p.extrude(body_sk, depth=thickness_mm * mm, name="Body")

    @p.sketch(p.offset_plane(p.XY_plane, thickness_mm * mm))
    def pocket_sk(sk):
        sk.polyline(
            [
                (-35.0 * mm, -70.0 * mm),
                (35.0 * mm, -70.0 * mm),
                (35.0 * mm, 70.0 * mm),
                (-35.0 * mm, 70.0 * mm),
            ],
            name="pocket",
        )
        return sk

    p.cut_extrude(pocket_sk, depth=pocket_depth_mm * mm, direction=-1, name="LighteningPocket")
    return p


def _assert_svg_has_numeric_ticks(svg_text: str) -> None:
    root = ET.fromstring(svg_text)
    assert root.tag.endswith("svg")
    texts = [el.text.strip() for el in root.iter() if el.tag.endswith("text") and el.text]
    mass_ticks = [t for t in texts if re.fullmatch(r"-?\d+\.\d{2}", t)]
    cost_ticks = [t for t in texts if re.fullmatch(r"\$-?\d+", t)]
    assert len(mass_ticks) >= 3, f"Expected >= 3 numeric Mass ticks, got {texts}"
    assert len(cost_ticks) >= 3, f"Expected >= 3 numeric Cost ticks, got {texts}"


def test_pocket_depth_monotonic_sf_and_mass_plain_tier() -> None:
    grid = [
        ("p12", {"thickness_mm": 56.0, "pocket_depth_mm": 12.0}),
        ("p20", {"thickness_mm": 56.0, "pocket_depth_mm": 20.0}),
        ("p26", {"thickness_mm": 56.0, "pocket_depth_mm": 26.0}),
    ]
    rep = run_closed_loop_part_trade_study(
        "Upright Pocket Trade (Plain)",
        _build_pocketed_upright,
        grid,
        constraints=ParametricTradeConstraints(min_safety_factor=1.0, max_mass_kg=10.0),
        use_occ=False,
        applied_load_n=5000.0,
    )
    by_id = {r.candidate_id: r for r in rep.results}
    assert by_id["p12"].mass_kg > by_id["p20"].mass_kg > by_id["p26"].mass_kg
    assert by_id["p12"].safety_factor > by_id["p20"].safety_factor > by_id["p26"].safety_factor
    _assert_svg_has_numeric_ticks(rep.to_pareto_svg())


@pytest.mark.occ
def test_pocket_depth_monotonic_sf_and_mass_live_occ() -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    grid = [
        ("p12", {"thickness_mm": 56.0, "pocket_depth_mm": 12.0}),
        ("p20", {"thickness_mm": 56.0, "pocket_depth_mm": 20.0}),
        ("p26", {"thickness_mm": 56.0, "pocket_depth_mm": 26.0}),
    ]
    rep = run_closed_loop_part_trade_study(
        "Upright Pocket Trade (OCC)",
        _build_pocketed_upright,
        grid,
        constraints=ParametricTradeConstraints(min_safety_factor=1.0, max_mass_kg=10.0),
        use_occ=True,
        applied_load_n=5000.0,
    )
    by_id = {r.candidate_id: r for r in rep.results}
    assert by_id["p12"].mass_kg > by_id["p20"].mass_kg > by_id["p26"].mass_kg
    assert by_id["p12"].safety_factor > by_id["p20"].safety_factor > by_id["p26"].safety_factor
    _assert_svg_has_numeric_ticks(rep.to_pareto_svg())
