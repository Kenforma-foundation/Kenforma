"""Export v9: Engineering Calculation-Sheet & Compliance Dossier Compiler.

Pure Python multi-discipline compliance dossier generator (zero OCC, PyQt6, or OpenGL):
- Structured `CalcInput`, `CalcEquationCheck`, `CalcSection`, and `CalcDossierSpec`
- Automatic safety-factor, margin %, and PASS/WARN/FAIL status evaluation
- Canonical SHA-256 tamper-evident signature + `verify_calc_dossier_signature`
- Self-contained HTML5, Markdown, and deterministic JSON compliance reports
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import html
import json
import math
from typing import Any

_STATUS_RANK = {'PASS': 0, 'WARN': 1, 'FAIL': 2}


@dataclass(frozen=True)
class CalcInput:
    """One named engineering input parameter with units and provenance."""

    name: str
    symbol: str
    value: Any
    units: str = ''
    source: str = ''

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError('CalcInput.name must be non-empty.')


@dataclass(frozen=True)
class CalcEquationCheck:
    """One governing equation compliance check against an allowable limit."""

    check_id: str
    description: str
    equation: str
    actual_value: float
    allowable_value: float
    units: str = ''
    relation: str = '<='
    warn_margin_pct: float = 10.0
    standard_ref: str = ''

    def __post_init__(self) -> None:
        if not self.check_id.strip() or not self.description.strip():
            raise ValueError('check_id and description must be non-empty.')
        if self.relation not in ('<=', '>='):
            raise ValueError(f"relation must be '<=' or '>=', got {self.relation!r}.")
        if not (math.isfinite(self.actual_value) and math.isfinite(self.allowable_value)):
            raise ValueError('actual_value and allowable_value must be finite.')
        if self.actual_value < 0.0 or self.allowable_value <= 0.0:
            raise ValueError('actual_value must be >= 0 and allowable_value must be > 0.')
        if not math.isfinite(self.warn_margin_pct) or self.warn_margin_pct < 0.0:
            raise ValueError('warn_margin_pct must be finite and >= 0.')


@dataclass(frozen=True)
class EvaluatedCheck:
    """Evaluated equation check with safety factor, margin %, and PASS/WARN/FAIL."""

    check_id: str
    description: str
    equation: str
    actual_value: float
    allowable_value: float
    units: str
    relation: str
    safety_factor: float
    margin_pct: float
    status: str
    standard_ref: str


@dataclass(frozen=True)
class CalcSection:
    """One discipline section within an engineering calculation dossier."""

    section_id: str
    title: str
    discipline: str
    summary: str = ''
    inputs: tuple[CalcInput, ...] = ()
    checks: tuple[CalcEquationCheck, ...] = ()

    def __post_init__(self) -> None:
        if not self.section_id.strip() or not self.title.strip():
            raise ValueError('section_id and title must be non-empty.')


@dataclass(frozen=True)
class EvaluatedSection:
    """Evaluated calculation section with rolled-up section status."""

    section_id: str
    title: str
    discipline: str
    summary: str
    inputs: tuple[CalcInput, ...]
    checks: tuple[EvaluatedCheck, ...]
    status: str


@dataclass(frozen=True)
class CalcDossierSpec:
    """Top-level engineering calculation-sheet & compliance dossier spec."""

    document_id: str
    title: str
    part_number: str
    revision: str
    author: str
    sections: tuple[CalcSection, ...]
    reviewer: str = ''
    classification: str = 'UNCONTROLLED'
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for fname in ('document_id', 'title', 'part_number', 'revision', 'author'):
            if not getattr(self, fname).strip():
                raise ValueError(f'{fname} must be non-empty.')
        if not self.sections:
            raise ValueError('CalcDossierSpec.sections must be non-empty.')


@dataclass(frozen=True)
class CompiledCalcDossier:
    """Compiled compliance dossier with SHA-256 signature, HTML5, Markdown & JSON."""

    document_id: str
    title: str
    part_number: str
    revision: str
    author: str
    reviewer: str
    classification: str
    overall_status: str
    counts_by_status: dict[str, int]
    min_safety_factor: float | None
    governing_check_id: str | None
    sections: tuple[EvaluatedSection, ...]
    notes: tuple[str, ...]
    content_sha256: str
    markdown: str
    html5: str

    def _canonical_body(self) -> dict[str, Any]:
        return {
            'document_id': self.document_id,
            'title': self.title,
            'part_number': self.part_number,
            'revision': self.revision,
            'author': self.author,
            'reviewer': self.reviewer,
            'classification': self.classification,
            'overall_status': self.overall_status,
            'counts_by_status': dict(self.counts_by_status),
            'min_safety_factor': self.min_safety_factor,
            'governing_check_id': self.governing_check_id,
            'sections': [
                {
                    'section_id': s.section_id,
                    'title': s.title,
                    'discipline': s.discipline,
                    'summary': s.summary,
                    'status': s.status,
                    'inputs': [asdict(inp) for inp in s.inputs],
                    'checks': [asdict(chk) for chk in s.checks],
                }
                for s in self.sections
            ],
            'notes': list(self.notes),
        }

    def to_dict(self) -> dict[str, Any]:
        data = self._canonical_body()
        data['content_sha256'] = self.content_sha256
        return data

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True)


def _compute_canonical_sha256(body: dict[str, Any]) -> str:
    encoded = json.dumps(body, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def _evaluate_check(chk: CalcEquationCheck) -> EvaluatedCheck:
    if chk.relation == '<=':
        sf = (chk.allowable_value / chk.actual_value) if chk.actual_value > 0.0 else 999.0
    else:
        sf = chk.actual_value / chk.allowable_value
    margin_pct = (sf - 1.0) * 100.0
    if sf < 1.0:
        status = 'FAIL'
    elif sf < 1.0 + (chk.warn_margin_pct / 100.0):
        status = 'WARN'
    else:
        status = 'PASS'
    return EvaluatedCheck(
        chk.check_id,
        chk.description,
        chk.equation,
        chk.actual_value,
        chk.allowable_value,
        chk.units,
        chk.relation,
        sf,
        margin_pct,
        status,
        chk.standard_ref,
    )


def _render_markdown(
    spec: CalcDossierSpec,
    sections: tuple[EvaluatedSection, ...],
    overall: str,
    counts: dict[str, int],
    min_sf: float | None,
    gov_id: str | None,
    sha256_hex: str,
) -> str:
    sf_str = f'{min_sf:.3f} ({gov_id})' if (min_sf is not None and gov_id is not None) else 'N/A'
    lines = [
        f'# {spec.title}',
        '',
        f'- **Document ID:** `{spec.document_id}` | **Part:** `{spec.part_number}` Rev `{spec.revision}`',
        f'- **Author:** {spec.author}' + (f' | **Reviewer:** {spec.reviewer}' if spec.reviewer else ''),
        f'- **Classification:** `{spec.classification}` | **Overall Status:** **`{overall}`**',
        f'- **Checks Summary:** PASS={counts["PASS"]}, WARN={counts["WARN"]}, FAIL={counts["FAIL"]} | **Min SF:** `{sf_str}`',
        '',
    ]
    for sec in sections:
        lines.append(f'## {sec.section_id}. {sec.title} [{sec.discipline}] — `{sec.status}`')
        if sec.summary:
            lines.append(sec.summary)
        if sec.inputs:
            lines.extend(['', '| Input | Symbol | Value | Units | Source |', '| --- | --- | ---: | --- | --- |'])
            for inp in sec.inputs:
                lines.append(f'| {inp.name} | `{inp.symbol}` | {inp.value} | {inp.units} | {inp.source or "-"} |')
        if sec.checks:
            lines.extend(['', '| ID | Check | Equation | Actual | Allowable | SF | Status |', '| --- | --- | --- | ---: | ---: | ---: | --- |'])
            for c in sec.checks:
                lines.append(
                    f'| {c.check_id} | {c.description} | `{c.equation}` | '
                    f'{c.actual_value:.4g} {c.units} | {c.relation} {c.allowable_value:.4g} {c.units} | '
                    f'{c.safety_factor:.2f} | **{c.status}** |'
                )
        lines.append('')
    if spec.notes:
        lines.append('## Notes')
        lines.extend(f'- {n}' for n in spec.notes)
        lines.append('')
    lines.append(f'_Tamper-Evident SHA-256:_ `{sha256_hex}`')
    return '\n'.join(lines)


def _render_html5(
    spec: CalcDossierSpec,
    sections: tuple[EvaluatedSection, ...],
    overall: str,
    counts: dict[str, int],
    sha256_hex: str,
) -> str:
    esc = html.escape
    parts = [
        '<!DOCTYPE html>',
        '<html lang="en">',
        '<head><meta charset="utf-8">',
        f'<title>{esc(spec.title)} ({esc(spec.document_id)})</title>',
        '<style>',
        'body{font-family:system-ui,sans-serif;margin:24px;color:#111;max-width:960px}',
        'table{border-collapse:collapse;width:100%;margin:10px 0 18px}',
        'th,td{border:1px solid #ccc;padding:6px 8px;font-size:13px;text-align:left}',
        'th{background:#f2f5f9}.badge{padding:2px 7px;border-radius:4px;font-weight:bold;font-size:12px}',
        '.badge-PASS{background:#d4f4dd;color:#0b5d1e}.badge-WARN{background:#fff3cd;color:#7a4f01}',
        '.badge-FAIL{background:#f8d7da;color:#842029}.meta{color:#444;font-size:13px}',
        '</style></head><body>',
        f'<h1>{esc(spec.title)} <span class="badge badge-{esc(overall)}">{esc(overall)}</span></h1>',
        f'<p class="meta">Doc: <strong>{esc(spec.document_id)}</strong> | Part: <strong>{esc(spec.part_number)}</strong> Rev <strong>{esc(spec.revision)}</strong> | Author: {esc(spec.author)} | Classification: {esc(spec.classification)}</p>',
        f'<p class="meta">Checks: PASS={counts["PASS"]}, WARN={counts["WARN"]}, FAIL={counts["FAIL"]}</p>',
    ]
    for sec in sections:
        parts.append(
            f'<h2>{esc(sec.section_id)}. {esc(sec.title)} ({esc(sec.discipline)}) '
            f'<span class="badge badge-{esc(sec.status)}">{esc(sec.status)}</span></h2>'
        )
        if sec.summary:
            parts.append(f'<p>{esc(sec.summary)}</p>')
        if sec.inputs:
            parts.append('<table><tr><th>Input</th><th>Symbol</th><th>Value</th><th>Units</th><th>Source</th></tr>')
            for inp in sec.inputs:
                parts.append(
                    f'<tr><td>{esc(inp.name)}</td><td><code>{esc(inp.symbol)}</code></td>'
                    f'<td>{esc(str(inp.value))}</td><td>{esc(inp.units)}</td><td>{esc(inp.source or "-")}</td></tr>'
                )
            parts.append('</table>')
        if sec.checks:
            parts.append('<table><tr><th>ID</th><th>Check</th><th>Equation</th><th>Actual</th><th>Allowable</th><th>SF</th><th>Status</th></tr>')
            for c in sec.checks:
                parts.append(
                    f'<tr><td>{esc(c.check_id)}</td><td>{esc(c.description)}</td><td><code>{esc(c.equation)}</code></td>'
                    f'<td>{c.actual_value:.4g} {esc(c.units)}</td><td>{esc(c.relation)} {c.allowable_value:.4g} {esc(c.units)}</td>'
                    f'<td>{c.safety_factor:.2f}</td><td><span class="badge badge-{esc(c.status)}">{esc(c.status)}</span></td></tr>'
                )
            parts.append('</table>')
    parts.append(f'<footer class="meta">SHA-256: <code>{esc(sha256_hex)}</code></footer></body></html>')
    return '\n'.join(parts)


def compile_calc_dossier(spec: CalcDossierSpec) -> CompiledCalcDossier:
    """Compile a multi-section engineering calculation dossier with SHA-256 signature."""
    if not isinstance(spec, CalcDossierSpec):
        raise TypeError(f'spec must be CalcDossierSpec, got {type(spec).__name__}.')

    eval_sections: list[EvaluatedSection] = []
    counts = {'PASS': 0, 'WARN': 0, 'FAIL': 0}
    overall = 'PASS'
    min_sf: float | None = None
    gov_id: str | None = None

    for sec in spec.sections:
        eval_chks = tuple(_evaluate_check(c) for c in sec.checks)
        sec_status = 'PASS'
        for ec in eval_chks:
            counts[ec.status] += 1
            if _STATUS_RANK[ec.status] > _STATUS_RANK[sec_status]:
                sec_status = ec.status
            if _STATUS_RANK[ec.status] > _STATUS_RANK[overall]:
                overall = ec.status
            if min_sf is None or ec.safety_factor < min_sf:
                min_sf = ec.safety_factor
                gov_id = ec.check_id
        eval_sections.append(
            EvaluatedSection(sec.section_id, sec.title, sec.discipline, sec.summary, sec.inputs, eval_chks, sec_status)
        )

    sec_tuple = tuple(eval_sections)
    provisional = CompiledCalcDossier(
        spec.document_id, spec.title, spec.part_number, spec.revision, spec.author,
        spec.reviewer, spec.classification, overall, counts, min_sf, gov_id,
        sec_tuple, spec.notes, '', '', '',
    )
    sha256_hex = _compute_canonical_sha256(provisional._canonical_body())
    md = _render_markdown(spec, sec_tuple, overall, counts, min_sf, gov_id, sha256_hex)
    html5 = _render_html5(spec, sec_tuple, overall, counts, sha256_hex)

    return CompiledCalcDossier(
        spec.document_id, spec.title, spec.part_number, spec.revision, spec.author,
        spec.reviewer, spec.classification, overall, counts, min_sf, gov_id,
        sec_tuple, spec.notes, sha256_hex, md, html5,
    )


def verify_calc_dossier_signature(payload_json: str) -> bool:
    """Verify the canonical SHA-256 tamper-evident signature of a JSON dossier."""
    data = json.loads(payload_json)
    if not isinstance(data, dict) or 'content_sha256' not in data:
        return False
    expected = str(data.pop('content_sha256'))
    return _compute_canonical_sha256(data) == expected
