"""CAD Release-Package Archiver, SHA-256 Checksum Manifest & Drawing Index.

Pure-Python stdlib release-engineering archiver (zero OCC, PyQt6, or OpenGL
dependencies):
  - Collects CAD/STEP/DXF/3MF/BOM/analysis artifacts deterministically from a
    staging directory and computes SHA-256 digests and byte sizes.
  - Validates required artifact categories and classification tags
    (``UNCONTROLLED`` / ``INTERNAL`` / ``CONTROLLED``).
  - Emits a canonical JSON manifest, Markdown release transmittal sheet with
    drawing index, and an optional byte-deterministic ``.zip`` archive.
  - Verifies staged directories or ``.zip`` archives against tamper, missing
    files, unexpected additions, and manifest hash mismatches.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Any
import zipfile

__all__ = [
    'VALID_CLASSIFICATIONS',
    'DrawingIndexRow',
    'ReleaseArtifactEntry',
    'ReleasePackageManifest',
    'ReleasePackageSpec',
    'ReleaseVerificationResult',
    'build_release_package',
    'classify_artifact_category',
    'verify_release_package',
]

VALID_CLASSIFICATIONS = ('UNCONTROLLED', 'INTERNAL', 'CONTROLLED')

_MANIFEST_NAME = 'release_manifest.json'
_TRANSMITTAL_NAME = 'RELEASE_TRANSMITTAL.md'
_FIXED_ZIP_DT = (2026, 1, 1, 0, 0, 0)

_EXT_CATEGORY: dict[str, str] = {
    '.kenforma': 'cad_source',
    '.step': 'step_3d',
    '.stp': 'step_3d',
    '.iges': 'step_3d',
    '.igs': 'step_3d',
    '.dxf': 'drawing',
    '.svg': 'drawing',
    '.pdf': 'drawing',
    '.kendraw': 'drawing',
    '.3mf': 'mesh_am',
    '.stl': 'mesh_am',
    '.md': 'analysis',
    '.txt': 'analysis',
}


def classify_artifact_category(rel_path: str) -> str:
    """Map a relative artifact path to its release-package category."""
    p = Path(rel_path)
    ext = p.suffix.lower()
    if ext in _EXT_CATEGORY:
        return _EXT_CATEGORY[ext]
    if ext in ('.csv', '.json'):
        return 'bom' if 'bom' in p.stem.lower() else 'analysis'
    return 'other'


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_manifest_hash(core_payload: dict[str, Any]) -> str:
    encoded = json.dumps(core_payload, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return _sha256_bytes(encoded)


@dataclass(frozen=True)
class ReleasePackageSpec:
    """Release package metadata, classification & required-category gate."""

    package_id: str
    part_number: str
    revision: str
    title: str
    classification: str = 'UNCONTROLLED'
    required_categories: tuple[str, ...] = ('cad_source', 'step_3d', 'drawing', 'bom')
    author: str = 'Kenforma Engineering'
    notes: str = ''


@dataclass(frozen=True)
class ReleaseArtifactEntry:
    """Single hashed file in a CAD release package."""

    rel_path: str
    category: str
    size_bytes: int
    sha256: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DrawingIndexRow:
    """Drawing sheet entry in the release transmittal index."""

    rel_path: str
    drawing_id: str
    format: str
    size_bytes: int
    sha256_short: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReleasePackageManifest:
    """Deterministic CAD release-package manifest and transmittal dossier."""

    package_id: str
    part_number: str
    revision: str
    title: str
    classification: str
    author: str
    notes: str
    required_categories: tuple[str, ...]
    missing_categories: tuple[str, ...]
    is_complete: bool
    total_files: int
    total_bytes: int
    artifacts: tuple[ReleaseArtifactEntry, ...]
    drawing_index: tuple[DrawingIndexRow, ...]
    manifest_sha256: str

    def _core_dict(self) -> dict[str, Any]:
        return {
            'package_id': self.package_id,
            'part_number': self.part_number,
            'revision': self.revision,
            'title': self.title,
            'classification': self.classification,
            'author': self.author,
            'notes': self.notes,
            'required_categories': list(self.required_categories),
            'missing_categories': list(self.missing_categories),
            'is_complete': self.is_complete,
            'total_files': self.total_files,
            'total_bytes': self.total_bytes,
            'artifacts': [a.to_dict() for a in self.artifacts],
            'drawing_index': [d.to_dict() for d in self.drawing_index],
        }

    def to_dict(self) -> dict[str, Any]:
        out = self._core_dict()
        out['manifest_sha256'] = self.manifest_sha256
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True) + '\n'

    def to_markdown(self) -> str:
        status = 'COMPLETE' if self.is_complete else f"INCOMPLETE (missing: {', '.join(self.missing_categories)})"
        lines = [
            f'# Release Transmittal — {self.part_number} Rev {self.revision}',
            '',
            f'- **Package ID:** `{self.package_id}`',
            f'- **Title:** {self.title}',
            f'- **Classification:** `{self.classification}`',
            f'- **Author:** {self.author}',
            f'- **Completeness:** {status}',
            f'- **Files / Bytes:** {self.total_files} files ({self.total_bytes} bytes)',
            f'- **Manifest SHA-256:** `{self.manifest_sha256}`',
            '',
            '## Drawing Index',
            '',
            '| Drawing ID | Format | Path | Size (B) | SHA-256 (12) |',
            '| --- | --- | --- | ---: | --- |',
        ]
        if self.drawing_index:
            for row in self.drawing_index:
                lines.append(f'| {row.drawing_id} | {row.format} | `{row.rel_path}` | {row.size_bytes} | `{row.sha256_short}` |')
        else:
            lines.append('| *(none)* | — | — | 0 | — |')
        lines.extend([
            '',
            '## Artifact Checksum Manifest',
            '',
            '| Category | Path | Size (B) | SHA-256 |',
            '| --- | --- | ---: | --- |',
        ])
        for art in self.artifacts:
            lines.append(f'| `{art.category}` | `{art.rel_path}` | {art.size_bytes} | `{art.sha256}` |')
        if self.notes:
            lines.extend(['', '## Notes', '', self.notes])
        return '\n'.join(lines) + '\n'


@dataclass(frozen=True)
class ReleaseVerificationResult:
    """Result of verifying a staged directory or .zip CAD release package."""

    is_valid: bool
    checked_files: int
    missing_files: tuple[str, ...]
    corrupted_files: tuple[str, ...]
    unexpected_files: tuple[str, ...]
    manifest_hash_ok: bool
    errors: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validate_spec(spec: ReleasePackageSpec) -> None:
    if not spec.package_id.strip():
        raise ValueError('package_id must be non-empty.')
    if not spec.part_number.strip():
        raise ValueError('part_number must be non-empty.')
    if not spec.revision.strip():
        raise ValueError('revision must be non-empty.')
    if spec.classification not in VALID_CLASSIFICATIONS:
        raise ValueError(f'classification must be one of {VALID_CLASSIFICATIONS}, got {spec.classification!r}.')


def _write_deterministic_zip(
    zip_path: Path,
    file_blobs: list[tuple[str, bytes]],
    manifest_json: str,
    transmittal_md: str,
) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    all_entries = list(file_blobs) + [
        (_MANIFEST_NAME, manifest_json.encode('utf-8')),
        (_TRANSMITTAL_NAME, transmittal_md.encode('utf-8')),
    ]
    all_entries.sort(key=_entry_name_key)
    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in all_entries:
            info = zipfile.ZipInfo(filename=arcname, date_time=_FIXED_ZIP_DT)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, payload)


def _entry_name_key(item: tuple[str, bytes]) -> str:
    return item[0]


def build_release_package(
    staging_dir: str | Path,
    spec: ReleasePackageSpec,
    *,
    output_zip: str | Path | None = None,
    write_manifest_to_staging: bool = False,
) -> ReleasePackageManifest:
    """Build a deterministic SHA-256 CAD release manifest and optional .zip archive."""
    _validate_spec(spec)
    root = Path(staging_dir)
    if not root.is_dir():
        raise FileNotFoundError(f'staging_dir does not exist or is not a directory: {root}')

    rel_paths: list[str] = []
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel in (_MANIFEST_NAME, _TRANSMITTAL_NAME) or any(part.startswith('.') for part in path.relative_to(root).parts):
            continue
        rel_paths.append(rel)
    rel_paths.sort()
    if not rel_paths:
        raise ValueError(f'No release artifacts found under {root}.')

    artifacts: list[ReleaseArtifactEntry] = []
    drawings: list[DrawingIndexRow] = []
    file_blobs: list[tuple[str, bytes]] = []
    present_cats: set[str] = set()
    total_bytes = 0

    for rel in rel_paths:
        raw = (root / rel).read_bytes()
        digest = _sha256_bytes(raw)
        cat = classify_artifact_category(rel)
        present_cats.add(cat)
        total_bytes += len(raw)
        artifacts.append(ReleaseArtifactEntry(rel, cat, len(raw), digest))
        file_blobs.append((rel, raw))
        if cat == 'drawing':
            p = Path(rel)
            drawings.append(DrawingIndexRow(
                rel_path=rel,
                drawing_id=p.stem,
                format=p.suffix.lstrip('.').upper(),
                size_bytes=len(raw),
                sha256_short=digest[:12],
            ))

    missing = tuple(c for c in spec.required_categories if c not in present_cats)
    is_complete = len(missing) == 0

    placeholder = ReleasePackageManifest(
        spec.package_id, spec.part_number, spec.revision, spec.title,
        spec.classification, spec.author, spec.notes,
        tuple(spec.required_categories), missing, is_complete,
        len(artifacts), total_bytes, tuple(artifacts), tuple(drawings), '',
    )
    m_hash = _canonical_manifest_hash(placeholder._core_dict())
    manifest = ReleasePackageManifest(
        spec.package_id, spec.part_number, spec.revision, spec.title,
        spec.classification, spec.author, spec.notes,
        tuple(spec.required_categories), missing, is_complete,
        len(artifacts), total_bytes, tuple(artifacts), tuple(drawings), m_hash,
    )

    m_json = manifest.to_json()
    t_md = manifest.to_markdown()
    if write_manifest_to_staging:
        (root / _MANIFEST_NAME).write_text(m_json, encoding='utf-8')
        (root / _TRANSMITTAL_NAME).write_text(t_md, encoding='utf-8')
    if output_zip is not None:
        _write_deterministic_zip(Path(output_zip), file_blobs, m_json, t_md)

    return manifest


def verify_release_package(package_path: str | Path) -> ReleaseVerificationResult:
    """Verify SHA-256 digests, completeness & manifest integrity of a .zip or staged dir."""
    target = Path(package_path)
    errors: list[str] = []
    missing: list[str] = []
    corrupted: list[str] = []
    unexpected: list[str] = []

    if target.is_file() and target.suffix.lower() == '.zip':
        with zipfile.ZipFile(target, 'r') as zf:
            names = set(zf.namelist())
            if _MANIFEST_NAME not in names:
                return ReleaseVerificationResult(False, 0, (_MANIFEST_NAME,), (), (), False, ('Missing release_manifest.json in zip.',))
            data = json.loads(zf.read(_MANIFEST_NAME).decode('utf-8'))
            file_map = {n: zf.read(n) for n in sorted(names) if n not in (_MANIFEST_NAME, _TRANSMITTAL_NAME)}
    elif target.is_dir():
        m_path = target / _MANIFEST_NAME
        if not m_path.is_file():
            return ReleaseVerificationResult(False, 0, (_MANIFEST_NAME,), (), (), False, ('Missing release_manifest.json in directory.',))
        data = json.loads(m_path.read_text(encoding='utf-8'))
        file_map = {}
        for p in sorted(target.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(target).as_posix()
            if rel in (_MANIFEST_NAME, _TRANSMITTAL_NAME) or any(part.startswith('.') for part in p.relative_to(target).parts):
                continue
            file_map[rel] = p.read_bytes()
    else:
        raise FileNotFoundError(f'package_path must be an existing .zip file or directory: {target}')

    recorded_hash = data.get('manifest_sha256', '')
    core = {k: v for k, v in data.items() if k != 'manifest_sha256'}
    manifest_hash_ok = bool(recorded_hash == _canonical_manifest_hash(core))
    if not manifest_hash_ok:
        errors.append('Manifest SHA-256 mismatch (manifest metadata may have been tampered with).')

    expected_paths: set[str] = set()
    checked = 0
    for art in data.get('artifacts', []):
        rel = art['rel_path']
        expected_paths.add(rel)
        if rel not in file_map:
            missing.append(rel)
            errors.append(f'Missing artifact: {rel}')
            continue
        checked += 1
        raw = file_map[rel]
        if len(raw) != art['size_bytes'] or _sha256_bytes(raw) != art['sha256']:
            corrupted.append(rel)
            errors.append(f'Checksum/size mismatch: {rel}')

    for rel in sorted(file_map):
        if rel not in expected_paths:
            unexpected.append(rel)
            errors.append(f'Unexpected unmanifested file: {rel}')

    is_valid = bool(manifest_hash_ok and not missing and not corrupted and not unexpected)
    return ReleaseVerificationResult(
        is_valid=is_valid,
        checked_files=checked,
        missing_files=tuple(missing),
        corrupted_files=tuple(corrupted),
        unexpected_files=tuple(unexpected),
        manifest_hash_ok=manifest_hash_ok,
        errors=tuple(errors),
    )
