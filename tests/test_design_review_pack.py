"""Tests for Export v13 Automated Design-Review (PDR/CDR/PRR) Sign-Off Pack."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from kenforma.export.as9102_fair_export import (
    As9102FairPackage,
    As9102Form1,
    As9102Form3Char,
    evaluate_fair_package,
)
from kenforma.export.design_review_pack import (
    DesignReviewMetadata,
    DesignReviewThresholds,
    build_design_review_pack,
    export_design_review_html,
    export_design_review_json,
    export_design_review_markdown,
    verify_design_review_seal,
    write_design_review_dossier,
)
from kenforma.export.erp_bom_exporter import BOMNode, rollup_erp_bom
from kenforma.plm.fmea_fta import FMEARowInput, analyze_design_fmea
from kenforma.plm.lifecycle_lca import BomLcaItem, evaluate_lifecycle_lca


def _sample_inputs(high_risk_fmea: bool = False, fair_fail: bool = False):
    bom = rollup_erp_bom(
        BOMNode(
            "ASM-900",
            "Actuator",
            make_or_buy="MAKE",
            unit_cost_usd=100.0,
            lead_time_days=4.0,
            children=(
                BOMNode("P-1", "Housing", make_or_buy="MAKE", unit_cost_usd=450.0, lead_time_days=10.0, unit_mass_kg=5.0, material="aluminum_6061"),
                BOMNode("P-2", "Shaft", make_or_buy="BUY", unit_cost_usd=120.0, lead_time_days=6.0, unit_mass_kg=2.5, material="steel_carbon"),
            ),
        )
    )
    fair = evaluate_fair_package(
        As9102FairPackage(
            form1=As9102Form1("ASM-900", "Actuator", "B", "SN-1", "FAIR-900", "Kenforma"),
            form3=(
                As9102Form3Char(1, "B2", "Bore 20.0 ±0.05", "CRITICAL", 20.0, -0.05, 0.05, "mm", 20.12 if fair_fail else 20.01),
            ),
        )
    )
    fmea = analyze_design_fmea(
        [
            FMEARowInput(
                "FM-1",
                "Housing",
                "Seal leak",
                "Pressure loss",
                "Groove wear",
                severity=9 if high_risk_fmea else 5,
                occurrence=7 if high_risk_fmea else 2,
                detection=6 if high_risk_fmea else 3,
            )
        ],
        title="Actuator DFMEA",
    )
    lca = evaluate_lifecycle_lca(
        "Actuator",
        [
            BomLcaItem("P-1", "Housing", "aluminum_6061", mass_kg=5.0, recycled_content_frac=0.6),
            BomLcaItem("P-2", "Shaft", "steel_carbon", mass_kg=2.5, recycled_content_frac=0.4),
        ],
    )
    return bom, fair, fmea, lca


def test_cdr_pack_approved_and_seal_verified(tmp_path: Path) -> None:
    bom, fair, fmea, lca = _sample_inputs()
    meta = DesignReviewMetadata("CDR-2026-90", "Orion Actuator", "CDR", "ASM-900", "B", "A. Eng", "Q. Lead", "2026-12-07")
    th = DesignReviewThresholds(
        max_bom_cost_usd=1000.0,
        max_critical_path_days=20.0,
        max_fmea_high_ap=0,
        max_fmea_rpn=100,
        require_fair_pass=True,
        max_cradle_to_gate_kgco2e=100.0,
        min_recyclability_rate=0.70,
    )
    pack = build_design_review_pack(meta, bom=bom, fair=fair, fmea=fmea, lca=lca, thresholds=th)
    assert pack.signoff_status == "APPROVED"
    assert pack.blocking_count == 0
    assert pack.warning_count == 0
    assert len(pack.canonical_sha256) == 64

    js = export_design_review_json(pack)
    assert verify_design_review_seal(js) is True
    tampered = json.loads(js)
    tampered["payload"]["signoff_status"] = "REJECTED"
    assert verify_design_review_seal(json.dumps(tampered)) is False

    md = export_design_review_markdown(pack)
    html_out = export_design_review_html(pack)
    assert "CDR Design-Review Sign-Off Pack" in md
    assert "<!doctype html>" in html_out

    paths = write_design_review_dossier(pack, tmp_path, stem="cdr_90")
    assert Path(paths["json"]).exists()
    assert Path(paths["markdown"]).exists()
    assert Path(paths["html"]).exists()
    assert verify_design_review_seal(Path(paths["json"]).read_text(encoding="utf-8")) is True


def test_prr_pack_rejected_on_fair_and_high_ap_fmea() -> None:
    bom, fair, fmea, lca = _sample_inputs(high_risk_fmea=True, fair_fail=True)
    meta = DesignReviewMetadata("PRR-2026-90", "Orion Actuator", "PRR", "ASM-900", "B", "A. Eng", "Q. Lead", "2026-12-07")
    pack = build_design_review_pack(meta, bom=bom, fair=fair, fmea=fmea, lca=lca)
    assert pack.signoff_status == "REJECTED"
    assert pack.blocking_count >= 2
    gate_ids = {f.gate_id for f in pack.findings if f.severity == "BLOCK"}
    assert "QA-FAIR" in gate_ids
    assert "REL-FMEA-AP" in gate_ids


def test_validation_errors() -> None:
    bad_meta = DesignReviewMetadata("R1", "Prog", "INVALID", "ASM-1", "A", "E", "Q", "2026-12-07")
    with pytest.raises(ValueError, match="stage"):
        build_design_review_pack(bad_meta)
    good_meta = DesignReviewMetadata("R1", "Prog", "PDR", "ASM-1", "A", "E", "Q", "2026-12-07")
    with pytest.raises(ValueError, match="At least one"):
        build_design_review_pack(good_meta)
