"""PLM v5 digital thread traceability, requirement-to-feature matrix & compliance dossier.

Pure-Python module with zero OCC, PyQt6, or OpenGL imports:
- Links engineering ``Requirement`` specifications to parametric CAD feature
  names and verification analysis/test IDs via ``TraceLink``.
- Computes coverage %, verification pass %, orphan/unverified requirements,
  failing margins, dangling links, and a reverse feature-change impact graph.
- Exports JSON (``.to_dict()``) and audit-ready Markdown compliance dossiers
  (``.to_markdown()``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

VALID_PRIORITIES = ('critical', 'high', 'medium', 'low')
VALID_VERIFICATION_METHODS = ('analysis', 'test', 'inspection', 'demonstration')
VALID_LINK_STATUSES = ('pass', 'fail', 'pending', 'waived')


@dataclass(frozen=True)
class Requirement:
    """One traceable engineering requirement in a digital thread."""

    req_id: str
    title: str
    category: str = 'structural'
    priority: str = 'high'
    verification_method: str = 'analysis'
    limit_description: str = ''
    target_value: float | None = None
    units: str = ''

    def __post_init__(self) -> None:
        rid = str(self.req_id).strip()
        if not rid:
            raise ValueError('req_id must be a non-empty string.')
        if not str(self.title).strip():
            raise ValueError('title must be a non-empty string.')
        if not str(self.category).strip():
            raise ValueError('category must be a non-empty string.')
        prio = str(self.priority).strip().lower()
        if prio not in VALID_PRIORITIES:
            raise ValueError(f'priority must be one of {VALID_PRIORITIES}, got {self.priority!r}.')
        vm = str(self.verification_method).strip().lower()
        if vm not in VALID_VERIFICATION_METHODS:
            raise ValueError(
                f'verification_method must be one of {VALID_VERIFICATION_METHODS}, got {self.verification_method!r}.'
            )
        if self.target_value is not None and not math.isfinite(float(self.target_value)):
            raise ValueError(f'target_value must be finite, got {self.target_value!r}.')
        object.__setattr__(self, 'req_id', rid)
        object.__setattr__(self, 'priority', prio)
        object.__setattr__(self, 'verification_method', vm)

    def to_dict(self) -> dict[str, Any]:
        return {
            'req_id': self.req_id,
            'title': self.title,
            'category': self.category,
            'priority': self.priority,
            'verification_method': self.verification_method,
            'limit_description': self.limit_description,
            'target_value': self.target_value,
            'units': self.units,
        }


@dataclass(frozen=True)
class TraceLink:
    """Digital-thread link between a requirement, CAD features, and verification evidence."""

    req_id: str
    feature_names: tuple[str, ...]
    verification_id: str
    status: str = 'pass'
    margin_pct: float | None = None
    measured_value: float | None = None
    notes: str = ''

    def __post_init__(self) -> None:
        rid = str(self.req_id).strip()
        if not rid:
            raise ValueError('req_id must be a non-empty string.')
        feats = tuple(str(f).strip() for f in self.feature_names if str(f).strip())
        if not feats:
            raise ValueError('feature_names must contain at least one non-empty feature name.')
        vid = str(self.verification_id).strip()
        if not vid:
            raise ValueError('verification_id must be a non-empty string.')
        st = str(self.status).strip().lower()
        if st not in VALID_LINK_STATUSES:
            raise ValueError(f'status must be one of {VALID_LINK_STATUSES}, got {self.status!r}.')
        if self.margin_pct is not None and not math.isfinite(float(self.margin_pct)):
            raise ValueError(f'margin_pct must be finite, got {self.margin_pct!r}.')
        if self.measured_value is not None and not math.isfinite(float(self.measured_value)):
            raise ValueError(f'measured_value must be finite, got {self.measured_value!r}.')
        object.__setattr__(self, 'req_id', rid)
        object.__setattr__(self, 'feature_names', feats)
        object.__setattr__(self, 'verification_id', vid)
        object.__setattr__(self, 'status', st)

    @property
    def is_failing(self) -> bool:
        if self.status == 'fail':
            return True
        return self.margin_pct is not None and float(self.margin_pct) < 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            'req_id': self.req_id,
            'feature_names': list(self.feature_names),
            'verification_id': self.verification_id,
            'status': self.status,
            'margin_pct': None if self.margin_pct is None else round(float(self.margin_pct), 4),
            'measured_value': self.measured_value,
            'notes': self.notes,
        }


@dataclass(frozen=True)
class TraceabilityMatrix:
    """Evaluated digital-thread traceability matrix and compliance dossier."""

    project_name: str
    revision: str
    requirements: tuple[Requirement, ...]
    links: tuple[TraceLink, ...]
    total_requirements: int
    linked_requirements: int
    verified_passing: int
    failing_count: int
    pending_count: int
    coverage_pct: float
    verification_pass_pct: float
    orphan_requirement_ids: tuple[str, ...]
    unverified_requirement_ids: tuple[str, ...]
    failing_requirement_ids: tuple[str, ...]
    dangling_link_req_ids: tuple[str, ...]
    feature_to_requirements: dict[str, tuple[str, ...]]
    compliant: bool

    def impacted_requirements(self, changed_features: Sequence[str]) -> tuple[str, ...]:
        """Return sorted requirement IDs impacted by changes to ``changed_features``."""
        impacted: set[str] = set()
        for feat in changed_features:
            for req_id in self.feature_to_requirements.get(str(feat).strip(), ()):
                impacted.add(req_id)
        return tuple(sorted(impacted))

    def to_dict(self) -> dict[str, Any]:
        return {
            'project_name': self.project_name,
            'revision': self.revision,
            'total_requirements': self.total_requirements,
            'linked_requirements': self.linked_requirements,
            'verified_passing': self.verified_passing,
            'failing_count': self.failing_count,
            'pending_count': self.pending_count,
            'coverage_pct': round(self.coverage_pct, 4),
            'verification_pass_pct': round(self.verification_pass_pct, 4),
            'orphan_requirement_ids': list(self.orphan_requirement_ids),
            'unverified_requirement_ids': list(self.unverified_requirement_ids),
            'failing_requirement_ids': list(self.failing_requirement_ids),
            'dangling_link_req_ids': list(self.dangling_link_req_ids),
            'feature_to_requirements': {k: list(v) for k, v in sorted(self.feature_to_requirements.items())},
            'compliant': self.compliant,
            'requirements': [r.to_dict() for r in self.requirements],
            'links': [lk.to_dict() for lk in self.links],
        }

    def to_markdown(self) -> str:
        status_str = 'COMPLIANT' if self.compliant else 'NON-COMPLIANT'
        lines = [
            f'# Compliance Dossier — {self.project_name} (Rev {self.revision})',
            '',
            f'- **Overall Status:** {status_str}',
            f'- **Total Requirements:** {self.total_requirements}',
            f'- **Trace Coverage:** {self.linked_requirements}/{self.total_requirements} ({self.coverage_pct:.1f}%)',
            f'- **Verified Passing:** {self.verified_passing}/{self.total_requirements} ({self.verification_pass_pct:.1f}%)',
            f'- **Failing:** {self.failing_count} | **Pending:** {self.pending_count} | **Orphans:** {len(self.orphan_requirement_ids)}',
            '',
            '## Requirement-to-Feature Traceability Matrix',
            '',
            '| Req ID | Title | Priority | Features | Verification | Status | Margin (%) |',
            '|---|---|---|---|---|---|---:|',
        ]
        links_by_req: dict[str, list[TraceLink]] = {}
        for lk in self.links:
            links_by_req.setdefault(lk.req_id, []).append(lk)

        for req in self.requirements:
            rlinks = links_by_req.get(req.req_id, [])
            if not rlinks:
                lines.append(f'| {req.req_id} | {req.title} | {req.priority} | — | — | ORPHAN | — |')
            else:
                for lk in rlinks:
                    feats = ', '.join(lk.feature_names)
                    mstr = '—' if lk.margin_pct is None else f'{lk.margin_pct:+.1f}%'
                    st = 'FAIL (neg margin)' if (lk.status == 'pass' and lk.is_failing) else lk.status.upper()
                    lines.append(
                        f'| {req.req_id} | {req.title} | {req.priority} | {feats} | {lk.verification_id} | {st} | {mstr} |'
                    )

        lines.extend(['', '## Feature Impact Graph', ''])
        for feat, reqs in sorted(self.feature_to_requirements.items()):
            lines.append(f'- `{feat}` -> {", ".join(reqs)}')

        if self.orphan_requirement_ids or self.failing_requirement_ids or self.dangling_link_req_ids:
            lines.extend(['', '## Findings & Exceptions', ''])
            if self.orphan_requirement_ids:
                lines.append(f'- **Orphan Requirements:** {", ".join(self.orphan_requirement_ids)}')
            if self.failing_requirement_ids:
                lines.append(f'- **Failing Requirements:** {", ".join(self.failing_requirement_ids)}')
            if self.dangling_link_req_ids:
                lines.append(f'- **Dangling Links:** {", ".join(self.dangling_link_req_ids)}')

        return '\n'.join(lines)


def evaluate_digital_thread(
    project_name: str,
    revision: str,
    requirements: Sequence[Requirement],
    links: Sequence[TraceLink],
) -> TraceabilityMatrix:
    """Evaluate requirement coverage, margins, impact graph, and compliance status."""
    pname = str(project_name).strip()
    rev = str(revision).strip()
    if not pname:
        raise ValueError('project_name must be a non-empty string.')
    if not rev:
        raise ValueError('revision must be a non-empty string.')
    if not requirements:
        raise ValueError('requirements must be a non-empty sequence.')

    req_map: dict[str, Requirement] = {}
    for req in requirements:
        if not isinstance(req, Requirement):
            raise TypeError(f'requirements must contain Requirement instances, got {type(req).__name__}.')
        if req.req_id in req_map:
            raise ValueError(f'Duplicate req_id {req.req_id!r}.')
        req_map[req.req_id] = req

    links_by_req: dict[str, list[TraceLink]] = {rid: [] for rid in req_map}
    dangling: set[str] = set()
    feat_map: dict[str, set[str]] = {}

    for lk in links:
        if not isinstance(lk, TraceLink):
            raise TypeError(f'links must contain TraceLink instances, got {type(lk).__name__}.')
        if lk.req_id not in req_map:
            dangling.add(lk.req_id)
            continue
        links_by_req[lk.req_id].append(lk)
        for feat in lk.feature_names:
            feat_map.setdefault(feat, set()).add(lk.req_id)

    orphans: list[str] = []
    unverified: list[str] = []
    failing: list[str] = []
    verified_passing = 0
    pending_count = 0

    for rid in req_map:
        rlinks = links_by_req[rid]
        if not rlinks:
            orphans.append(rid)
            unverified.append(rid)
            continue
        has_fail = any(lk.is_failing for lk in rlinks)
        has_pass_or_waived = any((lk.status in ('pass', 'waived') and not lk.is_failing) for lk in rlinks)
        if has_fail:
            failing.append(rid)
            unverified.append(rid)
        elif has_pass_or_waived:
            verified_passing += 1
        else:
            pending_count += 1
            unverified.append(rid)

    total = len(req_map)
    linked = total - len(orphans)
    cov_pct = 100.0 * linked / total
    pass_pct = 100.0 * verified_passing / total
    compliant = not orphans and not unverified and not failing and not dangling

    return TraceabilityMatrix(
        project_name=pname,
        revision=rev,
        requirements=tuple(requirements),
        links=tuple(links),
        total_requirements=total,
        linked_requirements=linked,
        verified_passing=verified_passing,
        failing_count=len(failing),
        pending_count=pending_count,
        coverage_pct=cov_pct,
        verification_pass_pct=pass_pct,
        orphan_requirement_ids=tuple(orphans),
        unverified_requirement_ids=tuple(unverified),
        failing_requirement_ids=tuple(failing),
        dangling_link_req_ids=tuple(sorted(dangling)),
        feature_to_requirements={k: tuple(sorted(v)) for k, v in sorted(feat_map.items())},
        compliant=compliant,
    )
