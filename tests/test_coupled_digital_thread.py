"""Tests for the Merkle-hashed digital thread ledger."""
from __future__ import annotations

import pytest

from kenforma.plm.coupled_digital_thread import (
    DigitalThreadLedger,
    MerkleInclusionProof,
    compute_merkle_root,
    verify_merkle_proof,
)


def test_zero_occ_import_and_merkle_chain() -> None:
    ledger = DigitalThreadLedger(part_id="KF-HUB-010", revision="B")
    ledger.record_bytes("source_kenforma", "part.kenforma", b"part = Part('hub')")
    ledger.record_json("brep_solid", "brep_fp", {"volume_mm3": 12000.0})
    ledger.record_json("fea_dfm_verdict", "fea_report", {"fos": 2.4, "pass": True})
    ledger.record_bytes("export_step", "hub.step", b"ISO-10303-21;")
    ledger.record_bytes("drawing_svg", "hub.svg", b"<svg/>")
    ledger.record_json("fair_bom", "as9102_fair", {"bom_items": 7})

    report = ledger.build_report()
    assert report.chain_complete is True
    assert report.missing_stages == ()
    assert report.artifact_count == 6
    assert len(report.merkle_root_hex) == 64

    for art in report.artifacts:
        proof = ledger.inclusion_proof(art.artifact_id)
        assert verify_merkle_proof(proof) is True


def test_tampered_proof_rejected_and_incomplete_chain_flagged() -> None:
    ledger = DigitalThreadLedger(part_id="KF-BRK-01", revision="A")
    ledger.record_bytes("source_kenforma", "brk.kenforma", b"src")
    ledger.record_json("fea_dfm_verdict", "dfm", {"ok": True})
    report = ledger.build_report()
    assert report.chain_complete is False
    assert "brep_solid" in report.missing_stages
    assert "export_step" in report.missing_stages

    proof = ledger.inclusion_proof("dfm")
    tampered = MerkleInclusionProof(
        artifact_id=proof.artifact_id,
        leaf_hex="0" * 64,
        root_hex=proof.root_hex,
        steps=proof.steps,
    )
    assert verify_merkle_proof(tampered) is False
    assert len(compute_merkle_root([])) == 64


@pytest.mark.occ
def test_live_occ_brep_digital_thread_fingerprint() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box_a = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    box_b = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    box_c = BRepPrimAPI_MakeBox(42.0, 30.0, 20.0).Shape()

    ledger_a = DigitalThreadLedger(part_id="KF-BOX-1")
    _, fp_a = ledger_a.record_occ_shape("solid_a", box_a)
    ledger_b = DigitalThreadLedger(part_id="KF-BOX-1")
    _, fp_b = ledger_b.record_occ_shape("solid_a", box_b)
    ledger_c = DigitalThreadLedger(part_id="KF-BOX-1")
    _, fp_c = ledger_c.record_occ_shape("solid_a", box_c)

    assert fp_a.n_solids == 1
    assert fp_a.n_faces == 6
    assert abs(fp_a.volume_mm3 - 24000.0) < 1e-3
    assert fp_a.sha256_hex == fp_b.sha256_hex
    assert ledger_a.merkle_root() == ledger_b.merkle_root()
    assert fp_a.sha256_hex != fp_c.sha256_hex
    manifest = ledger_a.to_manifest_dict()
    assert manifest["merkle_root_hex"] == ledger_a.merkle_root()
