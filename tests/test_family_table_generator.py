"""Tests for parametric part-family catalog generator from CSV/JSON tables."""

from __future__ import annotations

import json

import pytest

from kenforma.part.family_table_generator import (
    FamilyTemplateSpec,
    generate_family_catalog,
    generate_family_catalog_from_csv,
)


def test_family_catalog_from_csv_hollow_tube() -> None:
    tmpl = FamilyTemplateSpec(
        base_part_number="KF-SPACER",
        pn_pattern="{base}-{code}-L{length_mm:.0f}",
        geometry_kind="hollow_tube",
        material_name="Ti-6Al-4V",
        density_kg_m3=4430.0,
    )
    csv_text = (
        "code,outer_dia_mm,inner_dia_mm,length_mm\n"
        "M6-SHORT,12.0,6.5,10.0\n"
        "M6-LONG,12.0,6.5,25.0\n"
        "M8-STD,16.0,8.5,20.0\n"
    )
    cat = generate_family_catalog_from_csv(tmpl, csv_text)
    assert len(cat.members) == 3
    assert cat.members[0].part_number == "KF-SPACER-M6-LONG-L25"
    assert cat.max_mass_kg > cat.min_mass_kg > 0.0
    assert "KF-SPACER-M8-STD-L20" in cat.to_csv()
    parsed = json.loads(cat.to_json())
    assert len(parsed["members"]) == 3


def test_family_catalog_box_determinism_and_validation() -> None:
    tmpl = FamilyTemplateSpec("KF-BLK", geometry_kind="box", density_kg_m3=2700.0)
    rows = [
        {"code": "A", "length_mm": 50.0, "width_mm": 40.0, "height_mm": 10.0},
        {"code": "B", "length_mm": 100.0, "width_mm": 40.0, "height_mm": 10.0},
    ]
    c1 = generate_family_catalog(tmpl, rows)
    c2 = generate_family_catalog(tmpl, rows)
    assert c1.sha256 == c2.sha256
    assert abs(c1.members[0].mass_kg - 0.054) < 1e-6

    with pytest.raises(ValueError, match="Duplicate"):
        generate_family_catalog(tmpl, [rows[0], rows[0]])
    with pytest.raises(ValueError):
        FamilyTemplateSpec("BAD", geometry_kind="torus")
