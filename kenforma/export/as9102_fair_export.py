"""Export v12 — AS9102 Rev C FAIR (Forms 1/2/3) & CoC dossier with SHA-256 seal.

Pure-Python aerospace quality-assurance dossier exporter generating AS9102
Form 1 (Part Number Accountability), Form 2 (Materials/Processes/Functional
Tests), Form 3 (Characteristic Accountability with automatic tolerance
evaluation), and Certificate of Conformance in JSON, Markdown, and HTML with
canonical SHA-256 tamper-evident sealing and verification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class SubAssemblyRef:
    part_number: str
    part_name: str
    part_type: str = "detail"
    fair_identifier: str = ""


@dataclass(frozen=True)
class As9102Form1:
    part_number: str
    part_name: str
    part_revision: str
    serial_number: str
    fair_identifier: str
    organization_name: str
    supplier_code: str = ""
    po_number: str = ""
    drawing_number: str = ""
    drawing_revision: str = ""
    full_fai: bool = True
    partial_fai_reason: str = ""
    sub_assemblies: Tuple[SubAssemblyRef, ...] = field(default_factory=tuple)
    prepared_by: str = ""
    approved_by: str = ""
    date_iso: str = ""


@dataclass(frozen=True)
class As9102Form2Item:
    item_type: str
    name: str
    specification: str
    supplier_name: str
    lot_or_cert_number: str
    nadcap_accredited: bool = False
    pass_status: bool = True


@dataclass(frozen=True)
class As9102Form3Char:
    char_no: int
    reference_location: str
    requirement: str
    designator: str = "STANDARD"
    nominal: Optional[float] = None
    lower_tol: Optional[float] = None
    upper_tol: Optional[float] = None
    units: str = "mm"
    measured: Optional[float] = None
    measured_text: str = ""
    tooling_id: str = ""
    ncr_number: str = ""


@dataclass(frozen=True)
class CertificateOfConformance:
    coc_number: str
    lot_number: str
    quantity: int
    compliance_statement: str
    quality_rep: str
    date_iso: str
    referenced_standards: Tuple[str, ...] = ("AS9100D", "AS9102C")


@dataclass(frozen=True)
class As9102FairPackage:
    form1: As9102Form1
    form2: Tuple[As9102Form2Item, ...] = field(default_factory=tuple)
    form3: Tuple[As9102Form3Char, ...] = field(default_factory=tuple)
    coc: Optional[CertificateOfConformance] = None


@dataclass(frozen=True)
class EvaluatedCharResult:
    char_no: int
    reference_location: str
    designator: str
    requirement: str
    in_tolerance: bool
    deviation: Optional[float]
    margin_to_limit: Optional[float]
    ncr_number: str


@dataclass(frozen=True)
class FairEvaluationResult:
    fair_identifier: str
    part_number: str
    total_characteristics: int
    passed_characteristics: int
    failed_characteristics: int
    critical_failures: int
    form2_failures: int
    overall_status: str
    characteristics: Tuple[EvaluatedCharResult, ...]
    nonconformances: Tuple[str, ...]
    canonical_sha256: str


def _eval_char(ch: As9102Form3Char) -> EvaluatedCharResult:
    if ch.char_no < 1:
        raise ValueError("char_no must be >= 1")
    if ch.designator not in ("CRITICAL", "KEY", "MAJOR", "MINOR", "STANDARD"):
        raise ValueError(f"Unsupported designator {ch.designator!r}")

    if ch.nominal is not None and ch.lower_tol is not None and ch.upper_tol is not None and ch.measured is not None:
        if ch.lower_tol > ch.upper_tol:
            raise ValueError(f"Char {ch.char_no}: lower_tol must be <= upper_tol")
        lo = ch.nominal + ch.lower_tol
        hi = ch.nominal + ch.upper_tol
        in_tol = (lo <= ch.measured <= hi) and not bool(ch.ncr_number)
        dev = ch.measured - ch.nominal
        margin = min(ch.measured - lo, hi - ch.measured)
    else:
        in_tol = not bool(ch.ncr_number)
        dev = None
        margin = None

    return EvaluatedCharResult(
        char_no=ch.char_no,
        reference_location=ch.reference_location,
        designator=ch.designator,
        requirement=ch.requirement,
        in_tolerance=in_tol,
        deviation=dev,
        margin_to_limit=margin,
        ncr_number=ch.ncr_number,
    )


def _canonical_payload(pkg: As9102FairPackage, eval_rows: Sequence[EvaluatedCharResult], overall: str) -> Dict[str, Any]:
    f1 = pkg.form1
    return {
        "schema": "kenforma.as9102c.fair.v12",
        "overall_status": overall,
        "form1": {
            "part_number": f1.part_number,
            "part_name": f1.part_name,
            "part_revision": f1.part_revision,
            "serial_number": f1.serial_number,
            "fair_identifier": f1.fair_identifier,
            "organization_name": f1.organization_name,
            "supplier_code": f1.supplier_code,
            "po_number": f1.po_number,
            "drawing_number": f1.drawing_number,
            "drawing_revision": f1.drawing_revision,
            "full_fai": f1.full_fai,
            "partial_fai_reason": f1.partial_fai_reason,
            "sub_assemblies": [
                {
                    "part_number": s.part_number,
                    "part_name": s.part_name,
                    "part_type": s.part_type,
                    "fair_identifier": s.fair_identifier,
                }
                for s in f1.sub_assemblies
            ],
            "prepared_by": f1.prepared_by,
            "approved_by": f1.approved_by,
            "date_iso": f1.date_iso,
        },
        "form2": [
            {
                "item_type": it.item_type,
                "name": it.name,
                "specification": it.specification,
                "supplier_name": it.supplier_name,
                "lot_or_cert_number": it.lot_or_cert_number,
                "nadcap_accredited": it.nadcap_accredited,
                "pass_status": it.pass_status,
            }
            for it in pkg.form2
        ],
        "form3": [
            {
                "char_no": ch.char_no,
                "reference_location": ch.reference_location,
                "designator": ch.designator,
                "requirement": ch.requirement,
                "nominal": ch.nominal,
                "lower_tol": ch.lower_tol,
                "upper_tol": ch.upper_tol,
                "units": ch.units,
                "measured": ch.measured,
                "measured_text": ch.measured_text,
                "tooling_id": ch.tooling_id,
                "ncr_number": ch.ncr_number,
                "in_tolerance": ev.in_tolerance,
                "deviation": None if ev.deviation is None else round(ev.deviation, 6),
            }
            for ch, ev in zip(pkg.form3, eval_rows)
        ],
        "coc": None
        if pkg.coc is None
        else {
            "coc_number": pkg.coc.coc_number,
            "lot_number": pkg.coc.lot_number,
            "quantity": pkg.coc.quantity,
            "compliance_statement": pkg.coc.compliance_statement,
            "quality_rep": pkg.coc.quality_rep,
            "date_iso": pkg.coc.date_iso,
            "referenced_standards": list(pkg.coc.referenced_standards),
        },
    }


def _compute_sha256(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def evaluate_fair_package(pkg: As9102FairPackage) -> FairEvaluationResult:
    if not pkg.form1.part_number.strip() or not pkg.form1.fair_identifier.strip():
        raise ValueError("Form 1 requires non-empty part_number and fair_identifier")
    for it in pkg.form2:
        if it.item_type not in ("material", "process", "functional_test"):
            raise ValueError(f"Unsupported Form 2 item_type {it.item_type!r}")
    if pkg.coc is not None and pkg.coc.quantity < 1:
        raise ValueError("CertificateOfConformance quantity must be >= 1")

    eval_rows = tuple(_eval_char(ch) for ch in pkg.form3)
    passed = sum(1 for r in eval_rows if r.in_tolerance)
    failed = len(eval_rows) - passed
    crit_fail = sum(1 for r in eval_rows if not r.in_tolerance and r.designator in ("CRITICAL", "KEY"))
    f2_fail = sum(1 for it in pkg.form2 if not it.pass_status)

    nonconformances: List[str] = []
    for it in pkg.form2:
        if not it.pass_status:
            nonconformances.append(f"Form 2 {it.item_type} {it.name!r} ({it.specification}) failed")
    for r in eval_rows:
        if not r.in_tolerance:
            ncr = f" [NCR {r.ncr_number}]" if r.ncr_number else ""
            nonconformances.append(f"Form 3 Char #{r.char_no} ({r.designator}) out of tolerance{ncr}")

    overall = "PASS" if (failed == 0 and f2_fail == 0) else "FAIL"
    payload = _canonical_payload(pkg, eval_rows, overall)
    digest = _compute_sha256(payload)
    return FairEvaluationResult(
        fair_identifier=pkg.form1.fair_identifier,
        part_number=pkg.form1.part_number,
        total_characteristics=len(eval_rows),
        passed_characteristics=passed,
        failed_characteristics=failed,
        critical_failures=crit_fail,
        form2_failures=f2_fail,
        overall_status=overall,
        characteristics=eval_rows,
        nonconformances=tuple(nonconformances),
        canonical_sha256=digest,
    )


def export_fair_json(pkg: As9102FairPackage) -> str:
    ev = evaluate_fair_package(pkg)
    payload = _canonical_payload(pkg, ev.characteristics, ev.overall_status)
    doc = {
        "payload": payload,
        "seal": {"algorithm": "SHA-256", "sha256": ev.canonical_sha256},
    }
    return json.dumps(doc, indent=2, sort_keys=True)


def verify_fair_seal(exported_json_str: str) -> bool:
    doc = json.loads(exported_json_str)
    if not isinstance(doc, dict) or "payload" not in doc or "seal" not in doc:
        return False
    expected = _compute_sha256(doc["payload"])
    return doc["seal"].get("sha256") == expected


def export_fair_markdown(pkg: As9102FairPackage) -> str:
    ev = evaluate_fair_package(pkg)
    f1 = pkg.form1
    lines = [
        f"# AS9102C First Article Inspection Report — {f1.fair_identifier}",
        f"- **Part:** `{f1.part_number}` Rev `{f1.part_revision}` ({f1.part_name}) | S/N `{f1.serial_number}`",
        f"- **Organization:** {f1.organization_name} | **Status:** **{ev.overall_status}**",
        f"- **Characteristics:** {ev.passed_characteristics}/{ev.total_characteristics} PASS",
        "",
        "## Form 2 — Product Accountability",
        "| Type | Name | Spec | Lot/Cert | Status |",
        "| --- | --- | --- | --- | --- |",
    ]
    for it in pkg.form2:
        lines.append(f"| {it.item_type} | {it.name} | {it.specification} | {it.lot_or_cert_number} | {'PASS' if it.pass_status else 'FAIL'} |")
    lines += [
        "",
        "## Form 3 — Characteristic Accountability",
        "| # | Loc | Designator | Requirement | Measured | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for ch, r in zip(pkg.form3, ev.characteristics):
        meas = f"{ch.measured:.4f} {ch.units}" if ch.measured is not None else ch.measured_text
        lines.append(f"| {ch.char_no} | {ch.reference_location} | {ch.designator} | {ch.requirement} | {meas} | {'PASS' if r.in_tolerance else 'FAIL'} |")
    if pkg.coc is not None:
        lines += [
            "",
            f"## Certificate of Conformance ({pkg.coc.coc_number})",
            f"- Lot `{pkg.coc.lot_number}`, Qty `{pkg.coc.quantity}`, Rep: {pkg.coc.quality_rep} ({pkg.coc.date_iso})",
            f"- {pkg.coc.compliance_statement}",
        ]
    lines += ["", f"**SHA-256 Seal:** `{ev.canonical_sha256}`"]
    return "\n".join(lines)


def export_fair_html(pkg: As9102FairPackage) -> str:
    ev = evaluate_fair_package(pkg)
    e = html.escape
    f1 = pkg.form1
    rows_f3 = "".join(
        f"<tr><td>{ch.char_no}</td><td>{e(ch.reference_location)}</td><td>{e(ch.designator)}</td>"
        f"<td>{e(ch.requirement)}</td><td>{e(f'{ch.measured:.4f} {ch.units}' if ch.measured is not None else ch.measured_text)}</td>"
        f"<td>{'PASS' if r.in_tolerance else 'FAIL'}</td></tr>"
        for ch, r in zip(pkg.form3, ev.characteristics)
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>AS9102C FAIR {e(f1.fair_identifier)}</title></head><body>"
        f"<h1>AS9102C FAIR — {e(f1.fair_identifier)} ({e(ev.overall_status)})</h1>"
        f"<p>Part: {e(f1.part_number)} Rev {e(f1.part_revision)} ({e(f1.part_name)}) | S/N {e(f1.serial_number)}</p>"
        "<h2>Form 3 — Characteristics</h2>"
        f"<table border='1'><thead><tr><th>#</th><th>Loc</th><th>Class</th><th>Req</th><th>Measured</th><th>Status</th></tr></thead><tbody>{rows_f3}</tbody></table>"
        f"<footer><p>SHA-256 Seal: <code>{ev.canonical_sha256}</code></p></footer></body></html>"
    )


def write_fair_dossier(pkg: As9102FairPackage, output_dir: str | Path, stem: str = "as9102_fair") -> Dict[str, str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": str(out / f"{stem}.json"),
        "markdown": str(out / f"{stem}.md"),
        "html": str(out / f"{stem}.html"),
    }
    Path(paths["json"]).write_text(export_fair_json(pkg), encoding="utf-8")
    Path(paths["markdown"]).write_text(export_fair_markdown(pkg), encoding="utf-8")
    Path(paths["html"]).write_text(export_fair_html(pkg), encoding="utf-8")
    return paths
