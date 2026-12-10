"""Tests for kenforma.part.part_ir_serializer."""

from __future__ import annotations

import json
import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part.part_ir_serializer import (
    diff_part_ir,
    dumps_part_ir,
    loads_part_ir,
    serialize_part_to_ir,
)
from kenforma.units import UnitSystem, mm


def _make_sample_part(depth_mm: float = 12.0, add_fillet: bool = True) -> Part:
    part = Part(
        name="ir_bracket",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base_profile(sk):
        sk.polyline(
            [
                (0.0 * mm, 0.0 * mm),
                (60.0 * mm, 0.0 * mm),
                (60.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ],
            name="outline",
        )
        return sk

    part.extrude(base_profile, depth=depth_mm * mm, name="Base")
    if add_fillet:
        part.fillet(part.named_face("Base.top"), radius=2.0 * mm, name="TopFillet")
    return part


def test_part_ir_roundtrip_and_hash_determinism() -> None:
    p1 = _make_sample_part(depth_mm=12.0)
    p2 = _make_sample_part(depth_mm=12.0)

    ir1 = serialize_part_to_ir(p1)
    ir2 = serialize_part_to_ir(p2)
    assert ir1.sha256 == ir2.sha256
    assert ir1.part_name == "ir_bracket"
    assert len(ir1.features) >= 2

    text = dumps_part_ir(ir1)
    restored = loads_part_ir(text, verify_hash=True)
    assert restored == ir1


def test_part_ir_detects_hash_tamper() -> None:
    ir = serialize_part_to_ir(_make_sample_part())
    raw = json.loads(dumps_part_ir(ir))
    raw["part_name"] = "tampered_part"
    tampered_text = json.dumps(raw)

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        loads_part_ir(tampered_text, verify_hash=True)

    unverified = loads_part_ir(tampered_text, verify_hash=False)
    assert unverified.part_name == "tampered_part"


def test_part_ir_structural_diff() -> None:
    ir_a = serialize_part_to_ir(_make_sample_part(depth_mm=12.0, add_fillet=False))
    ir_b = serialize_part_to_ir(_make_sample_part(depth_mm=18.0, add_fillet=True))

    delta = diff_part_ir(ir_a, ir_b)
    assert delta["identical"] is False
    assert "TopFillet" in delta["added_features"]
    assert "Base" in delta["modified_features"]
    assert delta["removed_features"] == []
