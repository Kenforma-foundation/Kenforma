"""Export v13 — Automated Design-Review (PDR/CDR/PRR) Sign-Off Pack with SHA-256 seal.

Pure-Python enterprise design-review aggregator combining ERP BOM rollup,
AS9102 Rev C FAIR evaluation, AIAG-VDA Design FMEA Action Priority, and
ISO 14040 embodied-carbon LCA into a deterministic Markdown/JSON/HTML
sign-off dossier with canonical SHA-256 tamper-evident sealing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from kenforma.export.as9102_fair_export import FairEvaluationResult
from kenforma.export.erp_bom_exporter import ERPBOMSummary
from kenforma.plm.fmea_fta import FMEAReportResult
from kenforma.plm.lifecycle_lca import LifecycleLcaReport

VALID_REVIEW_STAGES = ("PDR", "CDR", "PRR")


@dataclass(frozen=True)
class DesignReviewMetadata:
    review_id: str
    program_name: str
    stage: str
    assembly_part_number: str
    assembly_revision: str
    lead_engineer: str
    quality_approver: str
    date_iso: str


@dataclass(frozen=True)
class DesignReviewThresholds:
    max_bom_cost_usd: Optional[float] = None
    max_critical_path_days: Optional[float] = None
    max_fmea_high_ap: int = 0
    max_fmea_rpn: int = 120
    require_fair_pass: bool = True
    max_cradle_to_gate_kgco2e: Optional[float] = None
    min_recyclability_rate: float = 0.0


@dataclass(frozen=True)
class ReviewGateFinding:
    gate_id: str
    discipline: str
    severity: str
    metric_name: str
    actual_value: str
    threshold_value: str
    message: str


@dataclass(frozen=True)
class DesignReviewPack:
    metadata: DesignReviewMetadata
    signoff_status: str
    bom_summary: Optional[Dict[str, Any]]
    fair_summary: Optional[Dict[str, Any]]
    fmea_summary: Optional[Dict[str, Any]]
    lca_summary: Optional[Dict[str, Any]]
    findings: Tuple[ReviewGateFinding, ...] = field(default_factory=tuple)
    blocking_count: int = 0
    warning_count: int = 0
    canonical_sha256: str = ""


def _compute_sha256(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _pack_payload(
    meta: DesignReviewMetadata,
    status: str,
    bom_s: Optional[Dict[str, Any]],
    fair_s: Optional[Dict[str, Any]],
    fmea_s: Optional[Dict[str, Any]],
    lca_s: Optional[Dict[str, Any]],
    findings: Tuple[ReviewGateFinding, ...],
) -> Dict[str, Any]:
    return {
        "schema": "kenforma.design_review_pack.v13",
        "metadata": {
            "review_id": meta.review_id,
            "program_name": meta.program_name,
            "stage": meta.stage,
            "assembly_part_number": meta.assembly_part_number,
            "assembly_revision": meta.assembly_revision,
            "lead_engineer": meta.lead_engineer,
            "quality_approver": meta.quality_approver,
            "date_iso": meta.date_iso,
        },
        "signoff_status": status,
        "bom_summary": bom_s,
        "fair_summary": fair_s,
        "fmea_summary": fmea_s,
        "lca_summary": lca_s,
        "findings": [
            {
                "gate_id": f.gate_id,
                "discipline": f.discipline,
                "severity": f.severity,
                "metric_name": f.metric_name,
                "actual_value": f.actual_value,
                "threshold_value": f.threshold_value,
                "message": f.message,
            }
            for f in findings
        ],
    }


def build_design_review_pack(
    metadata: DesignReviewMetadata,
    *,
    bom: Optional[ERPBOMSummary] = None,
    fair: Optional[FairEvaluationResult] = None,
    fmea: Optional[FMEAReportResult] = None,
    lca: Optional[LifecycleLcaReport] = None,
    thresholds: Optional[DesignReviewThresholds] = None,
) -> DesignReviewPack:
    if metadata.stage not in VALID_REVIEW_STAGES:
        raise ValueError(f"stage must be one of {VALID_REVIEW_STAGES}, got {metadata.stage!r}")
    if not metadata.review_id.strip() or not metadata.assembly_part_number.strip():
        raise ValueError("review_id and assembly_part_number must be non-empty")
    if bom is None and fair is None and fmea is None and lca is None:
        raise ValueError("At least one discipline artifact (bom, fair, fmea, or lca) is required")

    th = thresholds or DesignReviewThresholds(require_fair_pass=(metadata.stage == "PRR"))
    findings: List[ReviewGateFinding] = []

    bom_s: Optional[Dict[str, Any]] = None
    if bom is not None:
        bom_s = {
            "root_part_number": bom.root_part_number,
            "total_line_items": bom.total_line_items,
            "make_part_count": bom.make_part_count,
            "buy_part_count": bom.buy_part_count,
            "total_bom_cost_usd": round(bom.total_bom_cost_usd, 2),
            "total_mass_kg": round(bom.total_mass_kg, 4),
            "critical_path_days": round(bom.critical_path_days, 2),
        }
        if th.max_bom_cost_usd is not None:
            ok = bom.total_bom_cost_usd <= th.max_bom_cost_usd
            findings.append(
                ReviewGateFinding(
                    "BOM-COST",
                    "ERP_BOM",
                    "PASS" if ok else "BLOCK",
                    "total_bom_cost_usd",
                    f"{bom.total_bom_cost_usd:.2f}",
                    f"<= {th.max_bom_cost_usd:.2f}",
                    "BOM cost within target" if ok else "BOM cost exceeds budget ceiling",
                )
            )
        if th.max_critical_path_days is not None:
            ok = bom.critical_path_days <= th.max_critical_path_days
            findings.append(
                ReviewGateFinding(
                    "BOM-LEAD",
                    "ERP_BOM",
                    "PASS" if ok else "WARN",
                    "critical_path_days",
                    f"{bom.critical_path_days:.1f}",
                    f"<= {th.max_critical_path_days:.1f}",
                    "Lead time within schedule" if ok else "Critical-path lead time exceeds target",
                )
            )

    fair_s: Optional[Dict[str, Any]] = None
    if fair is not None:
        fair_s = {
            "fair_identifier": fair.fair_identifier,
            "overall_status": fair.overall_status,
            "passed_characteristics": fair.passed_characteristics,
            "total_characteristics": fair.total_characteristics,
            "critical_failures": fair.critical_failures,
            "form2_failures": fair.form2_failures,
            "fair_sha256": fair.canonical_sha256,
        }
        ok = fair.overall_status == "PASS"
        sev = "PASS" if ok else ("BLOCK" if th.require_fair_pass else "WARN")
        findings.append(
            ReviewGateFinding(
                "QA-FAIR",
                "AS9102_FAIR",
                sev,
                "overall_status",
                fair.overall_status,
                "PASS",
                "AS9102 FAIR passed all characteristics" if ok else f"FAIR failed ({fair.failed_characteristics} chars, {fair.form2_failures} Form 2)",
            )
        )
    elif th.require_fair_pass:
        findings.append(
            ReviewGateFinding(
                "QA-FAIR-MISSING",
                "AS9102_FAIR",
                "BLOCK",
                "fair_present",
                "missing",
                "required",
                f"AS9102 FAIR is required for {metadata.stage} sign-off",
            )
        )

    fmea_s: Optional[Dict[str, Any]] = None
    if fmea is not None:
        high_ap = int(fmea.counts_by_ap.get("HIGH", 0))
        med_ap = int(fmea.counts_by_ap.get("MEDIUM", 0))
        low_ap = int(fmea.counts_by_ap.get("LOW", 0))
        fmea_s = {
            "title": fmea.title,
            "total_items": fmea.total_items,
            "max_rpn": fmea.max_rpn,
            "mean_rpn": round(fmea.mean_rpn, 2),
            "high_ap": high_ap,
            "medium_ap": med_ap,
            "low_ap": low_ap,
        }
        ap_ok = high_ap <= th.max_fmea_high_ap
        findings.append(
            ReviewGateFinding(
                "REL-FMEA-AP",
                "FMEA",
                "PASS" if ap_ok else "BLOCK",
                "high_action_priority_count",
                str(high_ap),
                f"<= {th.max_fmea_high_ap}",
                "No unresolved HIGH AP failure modes" if ap_ok else f"{high_ap} HIGH AP failure mode(s) require mitigation",
            )
        )
        rpn_ok = fmea.max_rpn <= th.max_fmea_rpn
        findings.append(
            ReviewGateFinding(
                "REL-FMEA-RPN",
                "FMEA",
                "PASS" if rpn_ok else "WARN",
                "max_rpn",
                str(fmea.max_rpn),
                f"<= {th.max_fmea_rpn}",
                "Peak RPN within guideline" if rpn_ok else f"Peak RPN {fmea.max_rpn} exceeds {th.max_fmea_rpn}",
            )
        )

    lca_s: Optional[Dict[str, Any]] = None
    if lca is not None:
        peak_cbam = max((row.cbam_liability_eur for row in lca.cbam_sensitivity), default=0.0)
        lca_s = {
            "product_name": lca.product_name,
            "cradle_to_gate_kgco2e": round(lca.cradle_to_gate_kgco2e, 3),
            "net_lifecycle_kgco2e": round(lca.net_lifecycle_kgco2e, 3),
            "recycled_savings_pct": round(lca.recycled_savings_pct, 2),
            "recyclability_rate": round(lca.disassembly.recyclability_rate, 4),
            "disassembly_grade": lca.disassembly.grade,
            "peak_cbam_liability_eur": round(peak_cbam, 2),
        }
        if th.max_cradle_to_gate_kgco2e is not None:
            ok = lca.cradle_to_gate_kgco2e <= th.max_cradle_to_gate_kgco2e
            findings.append(
                ReviewGateFinding(
                    "SUS-CO2E",
                    "LCA",
                    "PASS" if ok else "BLOCK",
                    "cradle_to_gate_kgco2e",
                    f"{lca.cradle_to_gate_kgco2e:.2f}",
                    f"<= {th.max_cradle_to_gate_kgco2e:.2f}",
                    "Embodied carbon within budget" if ok else "Embodied carbon exceeds ceiling",
                )
            )
        if th.min_recyclability_rate > 0.0:
            ok = lca.disassembly.recyclability_rate >= th.min_recyclability_rate
            findings.append(
                ReviewGateFinding(
                    "SUS-RECYCLE",
                    "LCA",
                    "PASS" if ok else "WARN",
                    "recyclability_rate",
                    f"{lca.disassembly.recyclability_rate:.2f}",
                    f">= {th.min_recyclability_rate:.2f}",
                    "EoL recyclability meets target" if ok else "EoL recyclability below target",
                )
            )

    findings_t = tuple(findings)
    blockers = sum(1 for f in findings_t if f.severity == "BLOCK")
    warnings = sum(1 for f in findings_t if f.severity == "WARN")
    status = "REJECTED" if blockers > 0 else ("CONDITIONAL" if warnings > 0 else "APPROVED")
    payload = _pack_payload(metadata, status, bom_s, fair_s, fmea_s, lca_s, findings_t)
    digest = _compute_sha256(payload)
    return DesignReviewPack(
        metadata=metadata,
        signoff_status=status,
        bom_summary=bom_s,
        fair_summary=fair_s,
        fmea_summary=fmea_s,
        lca_summary=lca_s,
        findings=findings_t,
        blocking_count=blockers,
        warning_count=warnings,
        canonical_sha256=digest,
    )


def export_design_review_json(pack: DesignReviewPack) -> str:
    payload = _pack_payload(
        pack.metadata,
        pack.signoff_status,
        pack.bom_summary,
        pack.fair_summary,
        pack.fmea_summary,
        pack.lca_summary,
        pack.findings,
    )
    doc = {"payload": payload, "seal": {"algorithm": "SHA-256", "sha256": pack.canonical_sha256}}
    return json.dumps(doc, indent=2, sort_keys=True)


def verify_design_review_seal(exported_json_str: str) -> bool:
    doc = json.loads(exported_json_str)
    if not isinstance(doc, dict) or "payload" not in doc or "seal" not in doc:
        return False
    return doc["seal"].get("sha256") == _compute_sha256(doc["payload"])


def export_design_review_markdown(pack: DesignReviewPack) -> str:
    m = pack.metadata
    lines = [
        f"# {m.stage} Design-Review Sign-Off Pack — {m.review_id}",
        f"- **Program:** {m.program_name} | **Assembly:** `{m.assembly_part_number}` Rev `{m.assembly_revision}`",
        f"- **Decision:** **{pack.signoff_status}** (Blockers: {pack.blocking_count}, Warnings: {pack.warning_count})",
        f"- **Lead:** {m.lead_engineer} | **Quality Approver:** {m.quality_approver} | **Date:** {m.date_iso}",
        "",
        "## Gate Findings",
        "| Gate | Discipline | Severity | Metric | Actual | Threshold | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for f in pack.findings:
        lines.append(f"| {f.gate_id} | {f.discipline} | {f.severity} | {f.metric_name} | {f.actual_value} | {f.threshold_value} | {f.message} |")
    lines += ["", f"**SHA-256 Seal:** `{pack.canonical_sha256}`"]
    return "\n".join(lines)


def export_design_review_html(pack: DesignReviewPack) -> str:
    e = html.escape
    m = pack.metadata
    rows = "".join(
        f"<tr><td>{e(f.gate_id)}</td><td>{e(f.discipline)}</td><td>{e(f.severity)}</td>"
        f"<td>{e(f.metric_name)}</td><td>{e(f.actual_value)}</td><td>{e(f.threshold_value)}</td><td>{e(f.message)}</td></tr>"
        for f in pack.findings
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{e(m.stage)} Sign-Off {e(m.review_id)}</title></head><body>"
        f"<h1>{e(m.stage)} Design-Review Sign-Off — {e(m.review_id)} ({e(pack.signoff_status)})</h1>"
        f"<p>{e(m.program_name)} | Assembly {e(m.assembly_part_number)} Rev {e(m.assembly_revision)}</p>"
        f"<table border='1'><thead><tr><th>Gate</th><th>Discipline</th><th>Severity</th><th>Metric</th><th>Actual</th><th>Threshold</th><th>Notes</th></tr></thead><tbody>{rows}</tbody></table>"
        f"<footer><p>SHA-256 Seal: <code>{pack.canonical_sha256}</code></p></footer></body></html>"
    )


def write_design_review_dossier(pack: DesignReviewPack, output_dir: str | Path, stem: str = "design_review_pack") -> Dict[str, str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": str(out / f"{stem}.json"),
        "markdown": str(out / f"{stem}.md"),
        "html": str(out / f"{stem}.html"),
    }
    Path(paths["json"]).write_text(export_design_review_json(pack), encoding="utf-8")
    Path(paths["markdown"]).write_text(export_design_review_markdown(pack), encoding="utf-8")
    Path(paths["html"]).write_text(export_design_review_html(pack), encoding="utf-8")
    return paths
