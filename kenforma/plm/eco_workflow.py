"""Pure-Python PLM Engineering Change Order (ECO) approval workflow & vault bridge.

Zero OpenCASCADE, PyQt6, or OpenGL imports at module load time.

Provides:
- :class:`ECOStatus`, :class:`ECOWorkflowError`, :class:`ApproverSignoff`,
  :class:`EngineeringChangeOrder`
- :class:`ECOWorkflowManager` integrating :class:`LocalRevisionVault` and
  :func:`diff_boms`
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Sequence

from kenforma.plm.bom_diff import BOMNode, diff_boms
from kenforma.plm.vault import LifecycleState, LocalRevisionVault


class ECOStatus(str, Enum):
    """Engineering Change Order approval & implementation lifecycle state."""

    DRAFT = 'DRAFT'
    SUBMITTED = 'SUBMITTED'
    APPROVED = 'APPROVED'
    REJECTED = 'REJECTED'
    IMPLEMENTED = 'IMPLEMENTED'


class ECOWorkflowError(RuntimeError):
    """Raised on illegal ECO workflow transitions or signoff violations."""


@dataclass(frozen=True)
class ApproverSignoff:
    """Single role-based ECO review decision."""

    approver: str
    role: str
    decision: str
    comment: str = ''

    def __post_init__(self) -> None:
        if not str(self.approver).strip():
            raise ValueError('approver must be non-empty.')
        if not str(self.role).strip():
            raise ValueError('role must be non-empty.')
        if self.decision not in ('approved', 'rejected'):
            raise ValueError(f"decision must be 'approved' or 'rejected', got {self.decision!r}.")

    def to_dict(self) -> dict[str, Any]:
        return {
            'approver': self.approver,
            'role': self.role,
            'decision': self.decision,
            'comment': self.comment,
        }


@dataclass(frozen=True)
class EngineeringChangeOrder:
    """Immutable snapshot of an Engineering Change Order."""

    eco_id: str
    title: str
    author: str
    required_roles: tuple[str, ...]
    affected_part_numbers: tuple[str, ...]
    status: ECOStatus
    signoffs: tuple[ApproverSignoff, ...] = ()
    bom_diff_summary: dict[str, Any] | None = None
    implemented_revisions: tuple[tuple[str, str], ...] = ()

    @property
    def implemented_revisions_map(self) -> dict[str, str]:
        return dict(self.implemented_revisions)

    def to_dict(self) -> dict[str, Any]:
        return {
            'eco_id': self.eco_id,
            'title': self.title,
            'author': self.author,
            'required_roles': list(self.required_roles),
            'affected_part_numbers': list(self.affected_part_numbers),
            'status': self.status.value,
            'signoffs': [s.to_dict() for s in self.signoffs],
            'bom_diff_summary': self.bom_diff_summary,
            'implemented_revisions': dict(self.implemented_revisions),
        }


class ECOWorkflowManager:
    """Manages ECO creation, multi-role signoff gates, and vault revision bumps."""

    def __init__(self, vault: LocalRevisionVault) -> None:
        if not isinstance(vault, LocalRevisionVault):
            raise TypeError(
                f'vault must be a LocalRevisionVault, got {type(vault).__name__}.'
            )
        self._vault: LocalRevisionVault = vault
        self._ecos: dict[str, EngineeringChangeOrder] = {}

    @property
    def vault(self) -> LocalRevisionVault:
        return self._vault

    def _require(self, eco_id: str) -> EngineeringChangeOrder:
        key = str(eco_id).strip()
        if key not in self._ecos:
            raise KeyError(f'ECO {eco_id!r} not found.')
        return self._ecos[key]

    def get_eco(self, eco_id: str) -> EngineeringChangeOrder:
        return self._require(eco_id)

    def list_ecos(self) -> tuple[EngineeringChangeOrder, ...]:
        return tuple(self._ecos[k] for k in sorted(self._ecos))

    def create_eco(
        self,
        eco_id: str,
        title: str,
        author: str,
        old_bom: BOMNode | None = None,
        new_bom: BOMNode | None = None,
        affected_part_numbers: Sequence[str] = (),
        required_roles: Sequence[str] = ('mechanical', 'manufacturing', 'quality'),
    ) -> EngineeringChangeOrder:
        eid = str(eco_id).strip()
        ttl = str(title).strip()
        auth = str(author).strip()
        if not eid:
            raise ValueError('eco_id must be non-empty.')
        if not ttl:
            raise ValueError('title must be non-empty.')
        if not auth:
            raise ValueError('author must be non-empty.')
        if eid in self._ecos:
            raise ECOWorkflowError(f'ECO {eid!r} already exists.')

        roles = tuple(dict.fromkeys(str(r).strip().lower() for r in required_roles if str(r).strip()))
        if not roles:
            raise ValueError('required_roles must be non-empty.')

        if (old_bom is None) != (new_bom is None):
            raise ValueError('Provide both old_bom and new_bom, or neither.')

        bom_summary: dict[str, Any] | None = None
        affected_set: set[str] = {str(p).strip() for p in affected_part_numbers if str(p).strip()}
        if old_bom is not None and new_bom is not None:
            diff_report = diff_boms(old_bom, new_bom, eco_id=eid, description=ttl)
            bom_summary = diff_report.to_dict()
            affected_set.update(diff_report.affected_part_numbers)

        eco = EngineeringChangeOrder(
            eco_id=eid,
            title=ttl,
            author=auth,
            required_roles=roles,
            affected_part_numbers=tuple(sorted(affected_set)),
            status=ECOStatus.DRAFT,
            signoffs=(),
            bom_diff_summary=bom_summary,
            implemented_revisions=(),
        )
        self._ecos[eid] = eco
        return eco

    def submit_eco(self, eco_id: str) -> EngineeringChangeOrder:
        eco = self._require(eco_id)
        if eco.status != ECOStatus.DRAFT:
            raise ECOWorkflowError(
                f'Cannot submit ECO {eco.eco_id!r} from status {eco.status.value!r}; expected DRAFT.'
            )
        updated = replace(eco, status=ECOStatus.SUBMITTED)
        self._ecos[eco.eco_id] = updated
        return updated

    def record_signoff(
        self,
        eco_id: str,
        approver: str,
        role: str,
        approved: bool,
        comment: str = '',
    ) -> EngineeringChangeOrder:
        eco = self._require(eco_id)
        if eco.status != ECOStatus.SUBMITTED:
            raise ECOWorkflowError(
                f'Cannot record signoff on ECO {eco.eco_id!r} in status '
                f'{eco.status.value!r}; expected SUBMITTED.'
            )
        norm_role = str(role).strip().lower()
        if norm_role not in eco.required_roles:
            raise ValueError(
                f'Role {role!r} is not in required_roles {eco.required_roles} for ECO {eco.eco_id!r}.'
            )
        signoff = ApproverSignoff(
            approver=str(approver).strip(),
            role=norm_role,
            decision='approved' if approved else 'rejected',
            comment=str(comment),
        )
        # Replace any prior signoff for the same role
        new_signoffs = tuple(s for s in eco.signoffs if s.role != norm_role) + (signoff,)
        if not approved:
            new_status = ECOStatus.REJECTED
        else:
            approved_roles = {s.role for s in new_signoffs if s.decision == 'approved'}
            new_status = (
                ECOStatus.APPROVED
                if set(eco.required_roles).issubset(approved_roles)
                else ECOStatus.SUBMITTED
            )
        updated = replace(eco, status=new_status, signoffs=new_signoffs)
        self._ecos[eco.eco_id] = updated
        return updated

    def implement_eco(self, eco_id: str, user: str) -> EngineeringChangeOrder:
        eco = self._require(eco_id)
        usr = str(user).strip()
        if not usr:
            raise ValueError('user must be non-empty.')
        if eco.status != ECOStatus.APPROVED:
            raise ECOWorkflowError(
                f'Cannot implement ECO {eco.eco_id!r} in status '
                f'{eco.status.value!r}; ECO must be APPROVED first.'
            )

        vault_by_pn = {item.part_number: item for item in self._vault.list_items()}
        bumped: list[tuple[str, str]] = []
        for pn in eco.affected_part_numbers:
            item = vault_by_pn.get(pn)
            if item is None:
                continue
            if item.latest.state in (LifecycleState.RELEASED, LifecycleState.OBSOLETE):
                updated_item = self._vault.new_revision(pn, usr)
                bumped.append((pn, updated_item.current_revision))

        updated = replace(
            eco,
            status=ECOStatus.IMPLEMENTED,
            implemented_revisions=tuple(bumped),
        )
        self._ecos[eco.eco_id] = updated
        return updated

    def to_dict(self, eco_id: str) -> dict[str, Any]:
        return self._require(eco_id).to_dict()

    def to_markdown(self, eco_id: str) -> str:
        eco = self._require(eco_id)
        lines = [
            f'# {eco.eco_id}: {eco.title}',
            '',
            f'- **Status:** {eco.status.value}',
            f'- **Author:** {eco.author}',
            f'- **Required Roles:** {", ".join(eco.required_roles)}',
            f'- **Affected Parts:** {", ".join(eco.affected_part_numbers) or "(none)"}',
        ]
        if eco.signoffs:
            lines.extend(['', '## Signoffs', '', '| Role | Approver | Decision | Comment |', '| --- | --- | --- | --- |'])
            for s in eco.signoffs:
                lines.append(f'| {s.role} | {s.approver} | {s.decision} | {s.comment} |')
        if eco.implemented_revisions:
            lines.extend(['', '## Implemented Vault Revisions', ''])
            for pn, rev in eco.implemented_revisions:
                lines.append(f'- `{pn}` -> Rev `{rev}`')
        if eco.bom_diff_summary is not None:
            n_entries = len(eco.bom_diff_summary.get('entries', ()))
            lines.extend(['', f'## BOM Diff Summary ({n_entries} change entries)'])
        return '\n'.join(lines)


__all__ = [
    'ECOStatus',
    'ECOWorkflowError',
    'ApproverSignoff',
    'EngineeringChangeOrder',
    'ECOWorkflowManager',
]
