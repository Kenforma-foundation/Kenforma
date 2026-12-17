"""Regression tests for Issue #146: BOMTable SVG Y-unflip/placement & DetailView SVG geometry."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing import (
    BOMTable,
    DetailView,
    Drawing,
    DrawingMetadata,
    OrthographicView,
    Sheet,
)
from kenforma.drawing.tables import BOMRow
from kenforma.drawing.view._hidden_line import HiddenLineData
from kenforma.drawing.view.detail import _clip_hlr_to_circle_2d
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

_SVG_NS = "{http://www.w3.org/2000/svg}"


def test_bom_table_renders_right_side_up_and_top_right_in_svg_sheet(tmp_path: Path) -> None:
    d = Drawing(
        sheet=Sheet.B(scale="1:2"),
        metadata=DrawingMetadata(title="Upright Release"),
    )
    bom = BOMTable(
        rows=(
            BOMRow(item_no=1, part_name="Billet Upright", material="6061-T6", quantity=1, unit_mass_g=1420.0),
            BOMRow(item_no=2, part_name="Wheel Bearing", material="52100", quantity=2, unit_mass_g=310.0),
        ),
        title="PARTS LIST",
    )
    d.annotate(bom)

    out = tmp_path / "bom_sheet.svg"
    d.export(str(out), backend="svg")
    svg_text = out.read_text(encoding="utf-8")

    root = ET.fromstring(svg_text)
    bom_groups = [
        el for el in root.iter(f"{_SVG_NS}g")
        if "kenforma-bom-table" in (el.attrib.get("class") or "")
    ]
    assert len(bom_groups) == 1
    bom_g = bom_groups[0]

    # Must locally un-flip Y via scale(1,-1) so text renders right-side-up inside Y-up sheet
    xform = bom_g.attrib.get("transform", "")
    assert "scale(1,-1)" in xform, f"BOMTable missing scale(1,-1) Y-unflip: {xform!r}"

    # Default placement must be top-right inside Sheet.B (431.8 x 279.4 mm), NOT bottom-left (15, 15)
    m = re.search(r"translate\(([0-9.\-]+),([0-9.\-]+)\)", xform)
    assert m is not None
    tx, ty = float(m.group(1)), float(m.group(2))
    assert tx > 200.0, f"Expected BOMTable on right side of Sheet.B, got tx={tx}"
    assert ty > 200.0, f"Expected BOMTable near top of Sheet.B (above title block), got ty={ty}"

    # Standalone to_svg() stays Y-down (no scale(1,-1)) for Y-down composers
    standalone = bom.to_svg(10.0, 20.0)
    assert "scale(1,-1)" not in standalone


def test_bom_table_respects_explicit_pos_and_still_unflips_y(tmp_path: Path) -> None:
    d = Drawing(sheet=Sheet.B(scale="1:1"), metadata=DrawingMetadata(title="Custom Pos"))
    bom = BOMTable(
        rows=(BOMRow(item_no=1, part_name="Hub", material="6061-T6", quantity=1, unit_mass_g=500.0),),
        title="BOM",
        pos=(40.0, 120.0),
    )
    d.annotate(bom)
    out = tmp_path / "bom_custom.svg"
    d.export(str(out), backend="svg")
    root = ET.fromstring(out.read_text(encoding="utf-8"))
    bom_g = next(
        el for el in root.iter(f"{_SVG_NS}g")
        if "kenforma-bom-table" in (el.attrib.get("class") or "")
    )
    xform = bom_g.attrib["transform"]
    assert "scale(1,-1)" in xform
    m = re.search(r"translate\(([0-9.\-]+),([0-9.\-]+)\)", xform)
    assert m is not None
    assert abs(float(m.group(1)) - 40.0) < 1e-2
    assert float(m.group(2)) > 120.0


def test_clip_hlr_to_circle_2d_fallback_retains_interior_edges() -> None:
    hlr = HiddenLineData(
        visible_sharp=[
            [(-50.0, 0.0), (50.0, 0.0)],
            [(0.0, -50.0), (0.0, 50.0)],
            [(80.0, 80.0), (100.0, 80.0)],  # completely outside radius 20
        ],
    )
    hlr.recompute_bbox()
    clipped = _clip_hlr_to_circle_2d(hlr, 0.0, 0.0, 20.0)
    assert len(clipped.visible_sharp) == 2
    assert clipped.bbox is not None
    xmin, ymin, xmax, ymax = clipped.bbox
    assert abs(xmin - (-20.0)) < 1e-3 and abs(xmax - 20.0) < 1e-3
    assert abs(ymin - (-20.0)) < 1e-3 and abs(ymax - 20.0) < 1e-3


@pytest.mark.occ
def test_detail_view_renders_cropped_hlr_geometry_inside_boundary_circle_svg(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")

    part = Part(
        name="billet_upright",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def body_sk(sk):
        sk.polyline([(-65 * mm, -145 * mm), (65 * mm, -145 * mm), (65 * mm, 145 * mm), (-65 * mm, 145 * mm)], name="o")
        return sk

    part.extrude(body_sk, depth=76 * mm, symmetric=True, name="Body")

    @part.sketch(part.XY_plane)
    def hub_sk(sk):
        c = sk.point(0 * mm, 0 * mm)
        sk.circle(c, 32 * mm)
        return sk

    part.cut_extrude(hub_sk, depth=80 * mm, symmetric=True, name="HubBore")

    d = Drawing(sheet=Sheet.B(scale="1:2"), metadata=DrawingMetadata(title="Upright Release"))
    d.view(OrthographicView(part=part, projection="front", pos=(110.0, 150.0)))
    d.view(
        DetailView(
            part=part,
            projection="front",
            pos=(265.0, 75.0),
            scale=0.6,
            center_3d=(0.0, 130.0, 0.0),
            radius_3d=35.0,
            label="B",
        )
    )

    out = tmp_path / "upright_detail.svg"
    d.export(str(out), backend="svg")
    svg_text = out.read_text(encoding="utf-8")
    root = ET.fromstring(svg_text)

    # 1. Detail view clip group exists and contains non-empty <path> geometry
    detail_groups = [
        el for el in root.iter(f"{_SVG_NS}g")
        if (el.attrib.get("class") or "") == "detail-view"
    ]
    assert len(detail_groups) == 1
    assert "clip-path" in detail_groups[0].attrib
    detail_paths = list(detail_groups[0].iter(f"{_SVG_NS}path"))
    assert len(detail_paths) >= 1, "DetailView rendered zero <path> geometry inside detail-view clip group"

    # 2. Circular detail boundary sits at pos=(265, 75) with r = 35 * 0.6 = 21.0
    boundaries = [
        el for el in root.iter(f"{_SVG_NS}circle")
        if (el.attrib.get("class") or "") == "detail-boundary"
    ]
    assert len(boundaries) == 1
    assert abs(float(boundaries[0].attrib["cx"]) - 265.0) < 1e-2
    assert abs(float(boundaries[0].attrib["cy"]) - 75.0) < 1e-2
    assert abs(float(boundaries[0].attrib["r"]) - 21.0) < 1e-2

    # 3. Caption DETAIL B is emitted
    texts = [el.text or "" for el in root.iter(f"{_SVG_NS}text")]
    assert "DETAIL B" in texts
