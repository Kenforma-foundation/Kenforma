"""Tests for PLMXML 6.0 lightweight assembly-structure exporter and parser."""

from __future__ import annotations

import pytest

from kenforma.export.lightweight_plmxml import (
    PlmXmlInstanceSpec,
    PlmXmlPartSpec,
    export_lightweight_plmxml,
    parse_lightweight_plmxml,
)


def test_plmxml_export_and_roundtrip_parse() -> None:
    parts = [
        PlmXmlPartSpec("P_ASM", "ThrusterAsm", "B", "Mixed", mass_kg=0.0),
        PlmXmlPartSpec(
            "P_NOZ",
            "KortNozzle",
            "A",
            "Ti-6Al-4V",
            mass_kg=1.45,
            bbox_min_mm=(-60.0, -60.0, 0.0),
            bbox_max_mm=(60.0, 60.0, 80.0),
            representation_uri="models/kort_nozzle.jt",
            pmi_refs=("PMI-FLAT-01", "PMI-CONC-02"),
        ),
        PlmXmlPartSpec("P_BOLT", "M6Bolt", "A", "A286", mass_kg=0.02, representation_uri="models/m6.jt"),
    ]
    instances = [
        PlmXmlInstanceSpec("I_ROOT", "P_ASM", "RootAsm", child_instance_ids=("I_NOZ", "I_B1", "I_B2")),
        PlmXmlInstanceSpec("I_NOZ", "P_NOZ", "Nozzle_1"),
        PlmXmlInstanceSpec("I_B1", "P_BOLT", "Bolt_1"),
        PlmXmlInstanceSpec("I_B2", "P_BOLT", "Bolt_2"),
    ]
    res = export_lightweight_plmxml(parts, instances, root_instance_id="I_ROOT")
    assert res.part_count == 3
    assert res.instance_count == 4
    assert res.total_pmi_refs == 2
    assert abs(res.total_mass_kg - 1.49) < 1e-6

    parsed = parse_lightweight_plmxml(res.xml_text)
    assert parsed.schema_version == "6"
    assert len(parsed.part_ids) == 3
    assert len(parsed.instance_ids) == 4
    assert set(parsed.pmi_refs) == {"PMI-FLAT-01", "PMI-CONC-02"}
    assert "models/kort_nozzle.jt" in parsed.representation_uris
    assert abs(parsed.total_mass_kg - 1.49) < 1e-6


def test_plmxml_determinism_and_validation() -> None:
    parts = [PlmXmlPartSpec("P1", "Part1", mass_kg=0.5)]
    insts = [PlmXmlInstanceSpec("I1", "P1", "Inst1")]
    r1 = export_lightweight_plmxml(parts, insts, "I1")
    r2 = export_lightweight_plmxml(parts, insts, "I1")
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        export_lightweight_plmxml(parts, insts, "MISSING")
    with pytest.raises(ValueError):
        PlmXmlInstanceSpec("I1", "P1", "Bad", transform_4x4=(1.0, 0.0))
