"""Tests for Export v12 — AS9102 Rev C FAIR (Forms 1/2/3) & CoC dossier exporter."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from kenforma.export.as9102_fair_export import (
    As9102FairPackage,
    As9102Form1,
    As9102Form2Item,
    As9102Form3Char,
    CertificateOfConformance,
    evaluate_fair_package,
    export_fair_html,
    export_fair_json,
    export_fair_markdown,
    verify_fair_seal,
    write_fair_dossier,
)


def _sample_package(measured_bore: float = 20.01) -> As9102FairPackage:
    return As9102FairPackage(
        form1=As9102Form1(
            part_number="KF-AERO-1042",
            part_name="Turbine Bearing Housing",
            part_revision="C",
            serial_number="SN-0001",
            fair_identifier="FAIR-2026-088",
            organization_name="Kenforma AeroPrecision",
            supplier_code="CAGE-9KF01",
            po_number="PO-77412",
            drawing_number="DWG-1042",
            drawing_revision="C",
            prepared_by="Q. Inspector",
            approved_by="M. Quality",
            date_iso="2026-12-07",
        ),
        form2=(
            As9102Form2Item("material", "Ti-6Al-4V Bar", "AMS 4928", "TIMET", "HEAT-88412", True, True),
            As9102Form2Item("process", "Fluorescent Penetrant NDT", "ASTM E1417", "AeroNDT", "CERT-2219", True, True),
        ),
        form3=(
            As9102Form3Char(1, "B3", "Ø20.000 +0.021/-0.000", "CRITICAL", 20.0, 0.0, 0.021, "mm", measured_bore, tooling_id="CMM-01"),
            As9102Form3Char(2, "C4", "Length 50.00 ±0.10", "STANDARD", 50.0, -0.10, 0.10, "mm", 49.98, tooling_id="CMM-01"),
            As9102Form3Char(3, "D1", "Surface Finish Ra 0.8 max", "MAJOR", measured_text="Ra 0.62 um", tooling_id="PROF-02"),
        ),
        coc=CertificateOfConformance(
            coc_number="COC-2026-088",
            lot_number="LOT-42",
            quantity=12,
            compliance_statement="Parts conform to all drawing and AS9100D/AS9102C requirements.",
            quality_rep="M. Quality",
            date_iso="2026-12-07",
        ),
    )


def test_fair_evaluation_pass_and_tamper_evident_seal() -> None:
    pkg = _sample_package(measured_bore=20.01)
    ev = evaluate_fair_package(pkg)
    assert ev.overall_status == "PASS"
    assert ev.passed_characteristics == 3
    assert ev.failed_characteristics == 0
    assert ev.critical_failures == 0
    assert len(ev.canonical_sha256) == 64

    raw_json = export_fair_json(pkg)
    assert verify_fair_seal(raw_json) is True

    # Tampering with a single measured value invalidates the SHA-256 seal
    tampered = json.loads(raw_json)
    tampered["payload"]["form3"][0]["measured"] = 20.05
    assert verify_fair_seal(json.dumps(tampered)) is False


def test_fair_out_of_tolerance_critical_failure() -> None:
    pkg = _sample_package(measured_bore=20.035)
    ev = evaluate_fair_package(pkg)
    assert ev.overall_status == "FAIL"
    assert ev.failed_characteristics == 1
    assert ev.critical_failures == 1
    assert any("Char #1 (CRITICAL)" in msg for msg in ev.nonconformances)


def test_fair_markdown_html_and_write_dossier(tmp_path: Path) -> None:
    pkg = _sample_package()
    md = export_fair_markdown(pkg)
    html_out = export_fair_html(pkg)
    assert "AS9102C First Article Inspection Report" in md
    assert "Certificate of Conformance (COC-2026-088)" in md
    assert "<!doctype html>" in html_out
    assert "Turbine Bearing Housing" in html_out

    paths = write_fair_dossier(pkg, tmp_path, stem="fair_test")
    assert Path(paths["json"]).exists()
    assert Path(paths["markdown"]).exists()
    assert Path(paths["html"]).exists()
    assert verify_fair_seal(Path(paths["json"]).read_text(encoding="utf-8")) is True


def test_validation_errors() -> None:
    bad_f1 = As9102Form1("", "Name", "A", "SN1", "FAIR-1", "Org")
    with pytest.raises(ValueError, match="part_number"):
        evaluate_fair_package(As9102FairPackage(form1=bad_f1))
