"""Pure-Python PDM / PLM local revision vault, check-in/out locks & lifecycle engine.

Provides:
- :class:`LifecycleState` (``WIP``, ``IN_REVIEW``, ``RELEASED``, ``OBSOLETE``) with
  strict transition rules and immutable released-revision protection.
- :class:`VaultRevision`, :class:`VaultItem`, :class:`VaultIntegrityReport`, and
  :class:`LocalRevisionVault` with content-addressed SHA-256 blob storage,
  exclusive check-out locks, revision bumping (``A -> B -> C``), tamper detection,
  and JSON manifest persistence (``vault_index.json``).

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
import json
from pathlib import Path
from typing import Any


class VaultLockError(PermissionError):
    """Raised when an operation conflicts with another user's check-out lock."""


class VaultStateError(ValueError):
    """Raised on illegal lifecycle transitions or edits to immutable revisions."""


class LifecycleState(str, Enum):
    """PDM/PLM engineering revision lifecycle state."""

    WIP = 'WIP'
    IN_REVIEW = 'IN_REVIEW'
    RELEASED = 'RELEASED'
    OBSOLETE = 'OBSOLETE'


LEGAL_TRANSITIONS: dict[LifecycleState, frozenset[LifecycleState]] = {
    LifecycleState.WIP: frozenset({LifecycleState.IN_REVIEW}),
    LifecycleState.IN_REVIEW: frozenset({LifecycleState.WIP, LifecycleState.RELEASED}),
    LifecycleState.RELEASED: frozenset({LifecycleState.OBSOLETE}),
    LifecycleState.OBSOLETE: frozenset(),
}


def next_revision_code(current: str) -> str:
    """Increment an alphabetic revision code (``A -> B -> ... -> Z -> AA``)."""
    code = str(current).strip().upper()
    if not code or not code.isalpha():
        raise ValueError(f'Invalid alphabetic revision code {current!r}.')
    chars = list(code)
    idx = len(chars) - 1
    while idx >= 0:
        if chars[idx] != 'Z':
            chars[idx] = chr(ord(chars[idx]) + 1)
            return ''.join(chars)
        chars[idx] = 'A'
        idx -= 1
    return 'A' + ''.join(chars)


@dataclass(frozen=True)
class VaultRevision:
    """Single immutable or in-progress revision record stored in the vault."""

    revision: str
    sha256: str
    author: str
    message: str
    state: LifecycleState
    stored_relpath: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'revision': self.revision,
            'sha256': self.sha256,
            'author': self.author,
            'message': self.message,
            'state': self.state.value,
            'stored_relpath': self.stored_relpath,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VaultRevision:
        return cls(
            revision=str(data['revision']),
            sha256=str(data['sha256']),
            author=str(data['author']),
            message=str(data['message']),
            state=LifecycleState(str(data['state'])),
            stored_relpath=str(data['stored_relpath']),
        )


@dataclass(frozen=True)
class VaultItem:
    """Managed PDM part record with exclusive lock and ordered revision history."""

    part_number: str
    current_revision: str
    checked_out_by: str | None
    revisions: tuple[VaultRevision, ...]

    @property
    def latest(self) -> VaultRevision:
        for rev in self.revisions:
            if rev.revision == self.current_revision:
                return rev
        return self.revisions[-1]

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'current_revision': self.current_revision,
            'checked_out_by': self.checked_out_by,
            'revisions': [r.to_dict() for r in self.revisions],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VaultItem:
        return cls(
            part_number=str(data['part_number']),
            current_revision=str(data['current_revision']),
            checked_out_by=data.get('checked_out_by'),
            revisions=tuple(VaultRevision.from_dict(r) for r in data['revisions']),
        )


@dataclass(frozen=True)
class VaultIntegrityReport:
    """Result of SHA-256 content-addressed blob integrity verification."""

    ok: bool
    checked_blobs: int
    errors: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'ok': self.ok,
            'checked_blobs': self.checked_blobs,
            'errors': list(self.errors),
        }


class LocalRevisionVault:
    """Content-addressed local PDM/PLM revision vault with JSON manifest persistence."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir: Path = Path(root_dir)
        self.blobs_dir: Path = self.root_dir / 'blobs'
        self.index_path: Path = self.root_dir / 'vault_index.json'
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        self._items: dict[str, VaultItem] = {}
        if self.index_path.is_file():
            self._load()
        else:
            self._save()

    def _load(self) -> None:
        raw = json.loads(self.index_path.read_text(encoding='utf-8'))
        self._items = {
            pn: VaultItem.from_dict(entry)
            for pn, entry in raw.get('items', {}).items()
        }

    def _save(self) -> None:
        payload = {
            'schema_version': 1,
            'items': {pn: item.to_dict() for pn, item in sorted(self._items.items())},
        }
        tmp = self.index_path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        tmp.replace(self.index_path)

    def _require_item(self, part_number: str) -> VaultItem:
        pn = str(part_number).strip()
        if pn not in self._items:
            raise KeyError(f'Unknown part_number {part_number!r} in vault.')
        return self._items[pn]

    def _store_blob(self, source_path: str | Path) -> tuple[str, str]:
        src = Path(source_path)
        if not src.is_file():
            raise FileNotFoundError(f'Source file not found: {src}')
        data = src.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        rel = f'blobs/{digest[:2]}/{digest}'
        dest = self.root_dir / rel
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        return digest, rel

    def get_item(self, part_number: str) -> VaultItem:
        return self._require_item(part_number)

    def list_items(self) -> tuple[VaultItem, ...]:
        return tuple(self._items[k] for k in sorted(self._items))

    def create_or_checkin(
        self,
        part_number: str,
        source_path: str | Path,
        user: str,
        message: str = '',
    ) -> VaultItem:
        """Create revision ``A`` (WIP) or check in updated content to an unlocked/owned WIP revision."""
        pn = str(part_number).strip()
        usr = str(user).strip()
        if not pn:
            raise ValueError('part_number must be non-empty.')
        if not usr:
            raise ValueError('user must be non-empty.')

        digest, rel = self._store_blob(source_path)

        if pn not in self._items:
            rev = VaultRevision('A', digest, usr, str(message), LifecycleState.WIP, rel)
            item = VaultItem(pn, 'A', None, (rev,))
            self._items[pn] = item
            self._save()
            return item

        existing = self._items[pn]
        if existing.checked_out_by is not None and existing.checked_out_by != usr:
            raise VaultLockError(
                f'Part {pn!r} is checked out by {existing.checked_out_by!r}; cannot check in as {usr!r}.'
            )
        cur = existing.latest
        if cur.state is not LifecycleState.WIP:
            raise VaultStateError(
                f'Cannot check in to {pn!r} rev {cur.revision} in state {cur.state.value!r}; '
                'only WIP revisions accept check-in (call new_revision() to bump).'
            )

        updated_rev = VaultRevision(cur.revision, digest, usr, str(message), LifecycleState.WIP, rel)
        new_revs = tuple(updated_rev if r.revision == cur.revision else r for r in existing.revisions)
        item = VaultItem(pn, existing.current_revision, None, new_revs)
        self._items[pn] = item
        self._save()
        return item

    def checkout(self, part_number: str, user: str) -> VaultItem:
        """Acquire an exclusive check-out lock on a WIP part."""
        usr = str(user).strip()
        if not usr:
            raise ValueError('user must be non-empty.')
        item = self._require_item(part_number)
        if item.latest.state in (LifecycleState.RELEASED, LifecycleState.OBSOLETE):
            raise VaultStateError(
                f'Cannot check out {item.part_number!r} rev {item.current_revision} '
                f'in immutable state {item.latest.state.value!r}.'
            )
        if item.checked_out_by is not None and item.checked_out_by != usr:
            raise VaultLockError(
                f'Part {item.part_number!r} is already checked out by {item.checked_out_by!r}.'
            )
        updated = VaultItem(item.part_number, item.current_revision, usr, item.revisions)
        self._items[item.part_number] = updated
        self._save()
        return updated

    def release_lock(self, part_number: str, user: str) -> VaultItem:
        """Release an active check-out lock held by ``user``."""
        usr = str(user).strip()
        item = self._require_item(part_number)
        if item.checked_out_by is not None and item.checked_out_by != usr:
            raise VaultLockError(
                f'Part {item.part_number!r} is locked by {item.checked_out_by!r}; cannot release as {usr!r}.'
            )
        updated = VaultItem(item.part_number, item.current_revision, None, item.revisions)
        self._items[item.part_number] = updated
        self._save()
        return updated

    def transition_state(
        self,
        part_number: str,
        target_state: LifecycleState | str,
        user: str,
    ) -> VaultItem:
        """Advance or return the current revision along legal lifecycle transitions."""
        usr = str(user).strip()
        if not usr:
            raise ValueError('user must be non-empty.')
        target = target_state if isinstance(target_state, LifecycleState) else LifecycleState(str(target_state).upper())
        item = self._require_item(part_number)
        if item.checked_out_by is not None and item.checked_out_by != usr:
            raise VaultLockError(
                f'Part {item.part_number!r} is checked out by {item.checked_out_by!r}.'
            )
        cur = item.latest
        allowed = LEGAL_TRANSITIONS[cur.state]
        if target not in allowed:
            raise VaultStateError(
                f'Illegal lifecycle transition for {item.part_number!r} rev {cur.revision}: '
                f'{cur.state.value} -> {target.value}.'
            )
        new_rev = VaultRevision(cur.revision, cur.sha256, cur.author, cur.message, target, cur.stored_relpath)
        new_revs = tuple(new_rev if r.revision == cur.revision else r for r in item.revisions)
        lock = None if target in (LifecycleState.RELEASED, LifecycleState.OBSOLETE) else item.checked_out_by
        updated = VaultItem(item.part_number, item.current_revision, lock, new_revs)
        self._items[item.part_number] = updated
        self._save()
        return updated

    def new_revision(self, part_number: str, user: str) -> VaultItem:
        """Bump revision (``A -> B -> C``) from a ``RELEASED`` or ``OBSOLETE`` revision into ``WIP``."""
        usr = str(user).strip()
        if not usr:
            raise ValueError('user must be non-empty.')
        item = self._require_item(part_number)
        cur = item.latest
        if cur.state not in (LifecycleState.RELEASED, LifecycleState.OBSOLETE):
            raise VaultStateError(
                f'Cannot bump revision of {item.part_number!r} while rev {cur.revision} is {cur.state.value!r}; '
                'release current revision first.'
            )
        nxt_code = next_revision_code(cur.revision)
        nxt_rev = VaultRevision(
            nxt_code,
            cur.sha256,
            usr,
            f'Branched from rev {cur.revision}',
            LifecycleState.WIP,
            cur.stored_relpath,
        )
        updated = VaultItem(item.part_number, nxt_code, None, item.revisions + (nxt_rev,))
        self._items[item.part_number] = updated
        self._save()
        return updated

    def verify_integrity(self) -> VaultIntegrityReport:
        """Verify every referenced content-addressed blob exists and matches its SHA-256 digest."""
        errors: list[str] = []
        checked = 0
        for item in self.list_items():
            for rev in item.revisions:
                checked += 1
                blob_path = self.root_dir / rev.stored_relpath
                if not blob_path.is_file():
                    errors.append(f'{item.part_number} rev {rev.revision}: missing blob {rev.stored_relpath}')
                    continue
                actual = hashlib.sha256(blob_path.read_bytes()).hexdigest()
                if actual != rev.sha256:
                    errors.append(
                        f'{item.part_number} rev {rev.revision}: SHA-256 mismatch '
                        f'(expected {rev.sha256[:12]}, got {actual[:12]})'
                    )
        return VaultIntegrityReport(ok=(len(errors) == 0), checked_blobs=checked, errors=tuple(errors))
