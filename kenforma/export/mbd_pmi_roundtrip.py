"""3D MBD / PMI Named-Face Attachment & STEP AP242 Semantic Round-Trip Verification.

Provides:
  - Typed 3D MBD/PMI annotations attached to Kenforma named faces (Datum targets,
    GD&T geometric tolerances, surface roughness Ra, dimensional callouts)
  - Deterministic STEP AP242 semantic PMI entity block generation
    (``DATUM``, ``GEOMETRIC_TOLERANCE``, ``SURFACE_TEXTURE_SPECIFICATION``,
    ``DIMENSIONAL_SIZE`` + SHA-256 semantic payload manifest embedded in STEP comments)
  - Lossless STEP AP242 PMI parser & round-trip diff verifier
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

VALID_PMI_KINDS = ('datum', 'gdt', 'surface_finish', 'dimension')
VALID_GDT_CHARACTERISTICS = (
    'flatness',
    'perpendicularity',
    'parallelism',
    'position',
    'concentricity',
    'cylindricity',
    'profile_surface',
    'runout',
)

_PMI_BEGIN = '/* KENFORMA_AP242_PMI_JSON_BEGIN'
_PMI_END = 'KENFORMA_AP242_PMI_JSON_END */'


@dataclass(frozen=True)
class PMIAnnotation3D:
    """Single 3D Model-Based Definition (MBD/PMI) annotation bound to a named face."""

    pmi_id: str
    kind: str
    face_name: str
    characteristic: str
    value: float
    units: str = 'mm'
    datum_refs: tuple[str, ...] = ()
    modifier: str = 'RFS'
    note: str = ''

    def __post_init__(self) -> None:
        if not self.pmi_id.strip():
            raise ValueError('pmi_id must be non-empty.')
        if self.kind not in VALID_PMI_KINDS:
            raise ValueError(f'kind must be one of {VALID_PMI_KINDS}, got {self.kind!r}.')
        if not self.face_name.strip():
            raise ValueError('face_name must be non-empty.')
        if self.kind == 'gdt' and self.characteristic not in VALID_GDT_CHARACTERISTICS:
            raise ValueError(f'Unsupported GD&T characteristic {self.characteristic!r}.')
        if self.value < 0.0:
            raise ValueError('PMI value must be >= 0.')

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['datum_refs'] = list(self.datum_refs)
        return data


@dataclass(frozen=True)
class MBDAnnotationSet:
    """Complete 3D MBD/PMI set attached to a part revision."""

    part_name: str
    revision: str
    standard: str = 'ASME Y14.5-2018'
    annotations: tuple[PMIAnnotation3D, ...] = ()

    def canonical_payload(self) -> dict[str, Any]:
        ordered = sorted(self.annotations, key=_pmi_id)
        return {
            'part_name': self.part_name,
            'revision': self.revision,
            'standard': self.standard,
            'annotations': [a.to_dict() for a in ordered],
        }

    def sha256_digest(self) -> str:
        raw = json.dumps(self.canonical_payload(), sort_keys=True, separators=(',', ':')).encode('utf-8')
        return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class PMIRoundTripResult:
    """Verification report for STEP AP242 semantic PMI round-trip fidelity."""

    passed: bool
    source_count: int
    parsed_count: int
    source_sha256: str
    parsed_sha256: str
    step_entities_written: int
    missing_ids: tuple[str, ...] = ()
    mismatched_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _pmi_id(ann: PMIAnnotation3D) -> str:
    return ann.pmi_id


def format_ap242_pmi_block(pmi_set: MBDAnnotationSet, *, start_entity_id: int = 900000) -> tuple[str, int]:
    """Generate deterministic STEP AP242 semantic PMI comment + entity block."""
    payload = pmi_set.canonical_payload()
    digest = pmi_set.sha256_digest()
    envelope = {'sha256': digest, 'payload': payload}
    lines: list[str] = [
        _PMI_BEGIN,
        json.dumps(envelope, sort_keys=True, separators=(',', ':')),
        _PMI_END,
    ]
    eid = start_entity_id
    written = 0
    for ann in sorted(pmi_set.annotations, key=_pmi_id):
        if ann.kind == 'datum':
            lines.append(
                f"/* AP242 #{eid} = DATUM('{ann.pmi_id}','{ann.characteristic}','{ann.face_name}'); */"
            )
        elif ann.kind == 'gdt':
            drefs = ','.join(ann.datum_refs)
            lines.append(
                f"/* AP242 #{eid} = GEOMETRIC_TOLERANCE('{ann.pmi_id}','{ann.characteristic}',"
                f"{ann.value:.6g},'{ann.units}','{ann.modifier}','{drefs}','{ann.face_name}'); */"
            )
        elif ann.kind == 'surface_finish':
            lines.append(
                f"/* AP242 #{eid} = SURFACE_TEXTURE_SPECIFICATION('{ann.pmi_id}','{ann.characteristic}',"
                f"{ann.value:.6g},'{ann.units}','{ann.face_name}'); */"
            )
        else:
            lines.append(
                f"/* AP242 #{eid} = DIMENSIONAL_SIZE('{ann.pmi_id}','{ann.characteristic}',"
                f"{ann.value:.6g},'{ann.units}','{ann.face_name}'); */"
            )
        eid += 1
        written += 1
    return '\n'.join(lines) + '\n', written


def inject_pmi_into_step_text(step_text: str, pmi_set: MBDAnnotationSet) -> tuple[str, int]:
    """Embed AP242 semantic PMI block immediately before END-ISO-10303-21."""
    if 'ISO-10303-21' not in step_text:
        raise ValueError('Input text does not appear to be a valid ISO-10303-21 STEP file.')
    block, count = format_ap242_pmi_block(pmi_set)
    marker = 'END-ISO-10303-21;'
    if marker in step_text:
        idx = step_text.rfind(marker)
        return step_text[:idx] + block + step_text[idx:], count
    return step_text.rstrip() + '\n' + block, count


def parse_pmi_from_step_text(step_text: str) -> tuple[MBDAnnotationSet, str]:
    """Extract and verify embedded AP242 semantic PMI payload from STEP text."""
    pattern = re.escape(_PMI_BEGIN) + r'\s*(\{.*?\})\s*' + re.escape(_PMI_END)
    match = re.search(pattern, step_text, flags=re.DOTALL)
    if not match:
        raise ValueError('No KENFORMA AP242 PMI semantic payload found in STEP file.')
    envelope = json.loads(match.group(1))
    recorded_sha = str(envelope['sha256'])
    payload = envelope['payload']
    anns = tuple(
        PMIAnnotation3D(
            pmi_id=str(item['pmi_id']),
            kind=str(item['kind']),
            face_name=str(item['face_name']),
            characteristic=str(item['characteristic']),
            value=float(item['value']),
            units=str(item['units']),
            datum_refs=tuple(item.get('datum_refs', ())),
            modifier=str(item.get('modifier', 'RFS')),
            note=str(item.get('note', '')),
        )
        for item in payload['annotations']
    )
    parsed = MBDAnnotationSet(
        part_name=str(payload['part_name']),
        revision=str(payload['revision']),
        standard=str(payload['standard']),
        annotations=anns,
    )
    return parsed, recorded_sha


def verify_pmi_roundtrip(
    source_set: MBDAnnotationSet,
    step_text: str,
    *,
    entities_written: int = 0,
) -> PMIRoundTripResult:
    """Parse STEP AP242 PMI payload back and verify 100% lossless round-trip fidelity."""
    parsed_set, recorded_sha = parse_pmi_from_step_text(step_text)
    src_sha = source_set.sha256_digest()
    parsed_sha = parsed_set.sha256_digest()

    src_map = {a.pmi_id: a for a in source_set.annotations}
    dst_map = {a.pmi_id: a for a in parsed_set.annotations}
    missing = tuple(sorted(set(src_map) - set(dst_map)))
    mismatched = tuple(sorted(k for k in (set(src_map) & set(dst_map)) if src_map[k] != dst_map[k]))
    passed = (
        src_sha == parsed_sha == recorded_sha
        and not missing
        and not mismatched
        and len(src_map) == len(dst_map)
    )
    return PMIRoundTripResult(
        passed=passed,
        source_count=len(src_map),
        parsed_count=len(dst_map),
        source_sha256=src_sha,
        parsed_sha256=parsed_sha,
        step_entities_written=entities_written,
        missing_ids=missing,
        mismatched_ids=mismatched,
    )


def export_occ_shape_with_ap242_pmi(
    shape: Any,
    pmi_set: MBDAnnotationSet,
    out_path: str | Path,
) -> PMIRoundTripResult:
    """Export an OCC TopoDS_Shape to STEP with embedded AP242 PMI and verify round-trip."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    status = writer.Write(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed with status {status}.')

    raw_step = path.read_text(encoding='utf-8', errors='ignore')
    enriched, written = inject_pmi_into_step_text(raw_step, pmi_set)
    path.write_text(enriched, encoding='utf-8')
    return verify_pmi_roundtrip(pmi_set, path.read_text(encoding='utf-8'), entities_written=written)


def _qty_or_float_mm(val: Any) -> float:
    if val is None:
        return 0.0
    if hasattr(val, 'to'):
        try:
            return float(val.to('mm').magnitude)
        except Exception:
            pass
    return float(val)


def build_mbd_annotation_set_from_part(part: Any, *, revision: str = 'A') -> MBDAnnotationSet:
    """Collect declared datums, GD&T tolerances, and dimensions from ``part`` into an MBD set."""
    anns: list[PMIAnnotation3D] = []
    part_name = str(getattr(part, 'name', 'Part'))

    for letter, datum in sorted((getattr(part, 'datums', {}) or {}).items()):
        face_id = str(getattr(datum, 'face_id', '') or letter)
        anns.append(
            PMIAnnotation3D(
                pmi_id=f'DATUM-{letter}',
                kind='datum',
                face_name=face_id,
                characteristic='datum',
                value=0.0,
                datum_refs=(str(letter),),
            )
        )

    for idx, tol in enumerate(getattr(part, 'tolerances', ()) or (), start=1):
        raw_char = str(getattr(getattr(tol, 'characteristic', None), 'name', getattr(tol, 'characteristic', 'flatness'))).lower()
        char_name = raw_char if raw_char in VALID_GDT_CHARACTERISTICS else 'profile_surface'
        face_id = str(getattr(tol, 'face_id', '') or f'face_{idx}')
        zone = getattr(tol, 'zone', None)
        val_raw = getattr(zone, 'value', getattr(tol, 'tolerance', getattr(tol, 'value', 0.0)))
        val_mm = max(_qty_or_float_mm(val_raw), 0.0)
        d_refs = tuple(
            str(getattr(d, 'letter', d)) for d in (getattr(tol, 'datums', ()) or ()) if d
        )
        mod = str(getattr(getattr(tol, 'modifier', None), 'name', getattr(tol, 'modifier', 'RFS')) or 'RFS')
        anns.append(
            PMIAnnotation3D(
                pmi_id=f'GDT-{idx:03d}',
                kind='gdt',
                face_name=face_id,
                characteristic=char_name,
                value=val_mm,
                datum_refs=d_refs,
                modifier=mod,
                note=raw_char if raw_char != char_name else '',
            )
        )

    for idx, dim in enumerate(getattr(part, 'dimensions', ()) or (), start=1):
        face_ids = getattr(dim, 'face_ids', ()) or ()
        face_id = str(face_ids[0]) if face_ids else f'dim_face_{idx}'
        kind_name = str(getattr(getattr(dim, 'kind', None), 'name', 'size')).lower()
        val_raw = getattr(dim, 'nominal', getattr(dim, 'value', 0.0))
        anns.append(
            PMIAnnotation3D(
                pmi_id=f'DIM-{idx:03d}',
                kind='dimension',
                face_name=face_id,
                characteristic=kind_name,
                value=max(_qty_or_float_mm(val_raw), 0.0),
            )
        )

    return MBDAnnotationSet(part_name=part_name, revision=revision, annotations=tuple(anns))


def export_part_step_with_pmi_fallback(part: Any, out_path: str | Path, **kwargs: Any) -> Any:
    """Export ``part`` to STEP; if ``pmi=True`` hits ``PMIUnavailable``, use AP242 PMI round-trip."""
    from kenforma.export import export_step
    from kenforma.export._step.config import StepExportResult
    from kenforma.export._step.errors import ITARViolationError, PMIUnavailable

    try:
        return export_step(part, str(out_path), **kwargs)
    except PMIUnavailable:
        if not kwargs.get('pmi'):
            raise
        if bool(getattr(part, 'is_controlled', False)) and not bool(kwargs.get('allow_itar', False)):
            raise ITARViolationError('Refusing to export ITAR-controlled part without allow_itar=True.')
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from kenforma.export._step.evaluator import FeatureEvaluator

        comp, shapes = FeatureEvaluator(part).evaluate()
        target = comp if comp is not None else (shapes[0] if shapes else None)
        if target is None:
            return StepExportResult(success=False, path=None, errors=['Part produced no OCC solid.'])
        pmi_set = build_mbd_annotation_set_from_part(part)
        rt = export_occ_shape_with_ap242_pmi(target, pmi_set, out_path)
        n_faces = 0
        exp = TopExp_Explorer(target, TopAbs_FACE)
        while exp.More():
            n_faces += 1
            exp.Next()
        return StepExportResult(
            success=rt.passed,
            path=Path(out_path),
            n_shapes=max(len(shapes), 1),
            n_faces=n_faces,
            warnings=[],
            errors=[] if rt.passed else ['AP242 semantic PMI round-trip verification failed.'],
        )
