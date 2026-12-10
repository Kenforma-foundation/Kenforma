"""Tests for ASME Y14.5 Feature Control Frame & datum target SVG generator."""

from __future__ import annotations

import xml.etree.ElementTree as ET
import pytest

from kenforma.drawing.gdt_frame_svg import (
    CompositeFeatureControlFrame,
    DatumRef,
    DatumTarget,
    FcfSegment,
    FeatureControlFrame,
    VALID_CHARACTERISTICS,
    render_composite_fcf_svg,
    render_datum_target_svg,
    render_fcf_svg,
)
from kenforma.units import mm


def test_single_fcf_all_14_characteristics_valid_svg() -> None:
    for char in VALID_CHARACTERISTICS:
        fcf = FeatureControlFrame(
            characteristic=char,
            tolerance=0.05 * mm,
            diameter_zone=(char == "position"),
            modifier="MMC" if char == "position" else None,
            datums=(DatumRef("A"), DatumRef("B", "MMC")) if char != "flatness" else (),
        )
        res = render_fcf_svg(fcf)
        root = ET.fromstring(res.svg)
        assert root.tag.endswith("svg")
        assert res.width_mm > 0.0 and res.height_mm > 0.0
        assert res.compartment_count == (4 if char != "flatness" else 2)


def test_single_fcf_annotations_and_modifiers() -> None:
    fcf = FeatureControlFrame(
        characteristic="position",
        tolerance=0.10 * mm,
        diameter_zone=True,
        modifier="MMC",
        datums=(DatumRef("A"), DatumRef("B", "LMC"), DatumRef("C")),
        upper_text="4X Ø10.0 ±0.1",
        lower_text="THRU ALL",
    )
    res = render_fcf_svg(fcf)
    assert "Ø0.1" in res.svg
    assert "4X Ø10.0 ±0.1" in res.svg
    assert "THRU ALL" in res.svg
    assert res.compartment_count == 5


def test_composite_fcf_shared_symbol_and_validation() -> None:
    comp = CompositeFeatureControlFrame(
        characteristic="position",
        segments=(
            FcfSegment(0.25 * mm, diameter_zone=True, modifier="MMC", datums=(DatumRef("A"), DatumRef("B"), DatumRef("C"))),
            FcfSegment(0.05 * mm, diameter_zone=True, modifier="MMC", datums=(DatumRef("A"),)),
        ),
    )
    res = render_composite_fcf_svg(comp)
    root = ET.fromstring(res.svg)
    assert root.tag.endswith("svg")
    assert res.compartment_count == 1 + 4 + 2

    bad = CompositeFeatureControlFrame(
        characteristic="position",
        segments=(FcfSegment(0.05 * mm), FcfSegment(0.20 * mm)),
    )
    with pytest.raises(ValueError, match="lower segment tolerance"):
        render_composite_fcf_svg(bad)


def test_datum_target_svg_circle_and_area() -> None:
    t_circle = DatumTarget("A", 1, shape="circle", diameter=10.0 * mm)
    res_c = render_datum_target_svg(t_circle)
    assert "Ø10" in res_c.svg
    assert "A1" in res_c.svg
    ET.fromstring(res_c.svg)

    t_area = DatumTarget("B", 2, shape="area", width=12.0 * mm, height=6.0 * mm)
    res_a = render_datum_target_svg(t_area)
    assert "12.0x6.0" in res_a.svg
    assert "B2" in res_a.svg


def test_fcf_rejects_bare_float_tolerance() -> None:
    with pytest.raises(TypeError, match="pint length Quantity"):
        render_fcf_svg(FeatureControlFrame("flatness", tolerance=0.05))
