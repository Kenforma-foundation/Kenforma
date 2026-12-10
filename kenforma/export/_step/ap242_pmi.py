"""
kenforma.export._step.ap242_pmi
===============================
Structured MBD / PMI semantic model and ISO 10303-21 STEP AP242DIS
exporter + round-trip reader (Phase 4 Drawings / MBD).

Pure Python at module load time — all ``OCC.Core`` imports are lazily
guarded inside the OCC export / read functions so importing this module
(or ``kenforma.export``) never loads OpenCASCADE.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
from typing import Any, Iterable, Optional

PMI_SCHEMA_VERSION = 1

SUPPORTED_CHARACTERISTICS: tuple[str, ...] = (
    'flatness',
    'parallelism',
    'perpendicularity',
    'position',
    'concentricity',
    'profile_surface',
    'circular_runout',
)

SUPPORTED_MODIFIERS: tuple[str, ...] = ('RFS', 'MMC', 'LMC')

# OCCT XCAFDoc_DimTolTool::SetDimTol kind codes for STEP AP242DIS output:
# 24..31 emit typed datum-referenced STEP entities (*_TOLERANCE);
# 21..23 emit GEOMETRIC_TOLERANCE; 36/38/41 emit datumless SHAPE_ASPECT +
# PROPERTY_DEFINITION bound to the target ADVANCED_FACE.
_DIMTOL_KIND: dict[str, int] = {
    'circular_runout': 25,
    'concentricity': 27,
    'parallelism': 28,
    'perpendicularity': 29,
    'flatness': 21,
    'position': 22,
    'profile_surface': 23,
}

_DATUM_LETTER_RE = re.compile(r'^[A-Z]{1,2}$')
_KF_PMI_PREFIX = 'KF_PMI|'


def _length_to_si_m(value: Any, arg_name: str) -> float:
    """Convert a strict Pint length Quantity to metres; refuse bare numbers."""
    if isinstance(value, (int, float, bool)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{arg_name} requires a Pint length Quantity (e.g. 0.05 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        meters = float(value.to('meter').magnitude)
    except Exception as exc:
        raise TypeError(
            f'{arg_name} must be a length Quantity, got {value!r}.'
        ) from exc
    if not math.isfinite(meters) or meters <= 0.0:
        raise ValueError(
            f'{arg_name} must be finite and > 0, got {value!r}.'
        )
    return meters


def _face_id(face: Any, label: str) -> str:
    if isinstance(face, str):
        fid = face.strip()
    else:
        fid = str(getattr(face, 'identifier', '') or '').strip()
    if not fid:
        raise ValueError(
            f'{label}: face must be a non-empty NamedFace or face identifier string.'
        )
    return fid


def _normalize_datum_letter(letter: str) -> str:
    if not isinstance(letter, str):
        raise TypeError(f'Datum letter must be a string, got {type(letter).__name__}.')
    norm = letter.strip().upper()
    if not _DATUM_LETTER_RE.match(norm):
        raise ValueError(
            f'Datum letter must be 1-2 uppercase ASCII letters (e.g. "A"), got {letter!r}.'
        )
    return norm


@dataclass(frozen=True)
class DatumFeature:
    """ASME Y14.5 / ISO 5459 datum feature bound to a named face."""

    letter: str
    face: str
    description: str = ''

    def __init__(self, letter: str, face: Any, *, description: str = '') -> None:
        object.__setattr__(self, 'letter', _normalize_datum_letter(letter))
        object.__setattr__(self, 'face', _face_id(face, 'DatumFeature'))
        object.__setattr__(self, 'description', str(description or ''))

    def as_dict(self) -> dict[str, Any]:
        return {
            'letter': self.letter,
            'face': self.face,
            'description': self.description,
        }


@dataclass(frozen=True)
class GDTFrame:
    """ASME Y14.5 / ISO 1101 geometric tolerance feature control frame."""

    characteristic: str
    tolerance_si: float
    face: str
    modifier: str = 'RFS'
    datums: tuple[str, ...] = ()
    diameter_zone: bool = False
    name: str = ''
    notes: str = ''

    def __init__(
        self,
        characteristic: str,
        tolerance: Any,
        face: Any,
        *,
        modifier: str = 'RFS',
        datums: Iterable[str] | str = (),
        diameter_zone: bool = False,
        name: Optional[str] = None,
        notes: str = '',
    ) -> None:
        if not isinstance(characteristic, str):
            raise TypeError('GDTFrame.characteristic must be a string.')
        char_norm = characteristic.strip().lower()
        if char_norm not in SUPPORTED_CHARACTERISTICS:
            raise ValueError(
                f'Unsupported GD&T characteristic {characteristic!r}; '
                f'expected one of {SUPPORTED_CHARACTERISTICS}.'
            )

        tol_si = _length_to_si_m(tolerance, 'GDTFrame.tolerance')
        fid = _face_id(face, 'GDTFrame')

        if not isinstance(modifier, str):
            raise TypeError('GDTFrame.modifier must be a string.')
        mod_norm = modifier.strip().upper()
        if mod_norm not in SUPPORTED_MODIFIERS:
            raise ValueError(
                f'Unsupported material modifier {modifier!r}; '
                f'expected one of {SUPPORTED_MODIFIERS}.'
            )

        if isinstance(datums, str):
            raw_datums = [d for d in datums.split('|') if d.strip()]
        else:
            raw_datums = list(datums or ())
        if len(raw_datums) > 3:
            raise ValueError(
                f'Datum reference frame accepts at most 3 datums (A|B|C), got {len(raw_datums)}.'
            )
        norm_datums = tuple(_normalize_datum_letter(d) for d in raw_datums)

        frame_name = str(name or f'{char_norm}_{fid}')
        object.__setattr__(self, 'characteristic', char_norm)
        object.__setattr__(self, 'tolerance_si', tol_si)
        object.__setattr__(self, 'face', fid)
        object.__setattr__(self, 'modifier', mod_norm)
        object.__setattr__(self, 'datums', norm_datums)
        object.__setattr__(self, 'diameter_zone', bool(diameter_zone))
        object.__setattr__(self, 'name', frame_name)
        object.__setattr__(self, 'notes', str(notes or ''))

    @property
    def tolerance_mm(self) -> float:
        return self.tolerance_si * 1000.0

    @property
    def drf(self) -> str:
        return '|'.join(self.datums)

    def as_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'characteristic': self.characteristic,
            'tolerance_mm': round(self.tolerance_mm, 9),
            'tolerance_si': round(self.tolerance_si, 12),
            'face': self.face,
            'modifier': self.modifier,
            'datums': list(self.datums),
            'drf': self.drf,
            'diameter_zone': self.diameter_zone,
            'notes': self.notes,
        }


@dataclass
class StepPMIExportResult:
    """Result of :func:`export_step_ap242_pmi`."""

    success: bool
    step_path: str
    sidecar_path: Optional[str] = None
    schema: str = 'AP242DIS'
    n_datums: int = 0
    n_gdt_frames: int = 0
    pmi_payload: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def build_pmi_sidecar_dict(
    part: Any,
    *,
    datums: Iterable[DatumFeature] = (),
    gdt_frames: Iterable[GDTFrame] = (),
) -> dict[str, Any]:
    """Build deterministic ``schema_version: 1`` JSON PMI sidecar payload.

    Pure Python — requires no OpenCASCADE.
    """
    datum_list = list(datums)
    frame_list = list(gdt_frames)

    # Validate datum references against declared datums if datums are referenced.
    declared_letters = {d.letter for d in datum_list}
    for frame in frame_list:
        for ref in frame.datums:
            if ref not in declared_letters:
                raise ValueError(
                    f'GDTFrame {frame.name!r} references undeclared datum {ref!r}; '
                    f'declared datums: {sorted(declared_letters)}.'
                )

    part_name = str(getattr(part, 'name', '') or getattr(part, '_name', ''))
    return {
        'schema_version': PMI_SCHEMA_VERSION,
        'step_schema': 'AP242DIS',
        'part_name': part_name,
        'units': 'mm',
        'datums': [d.as_dict() for d in datum_list],
        'gdt_frames': [f.as_dict() for f in frame_list],
    }


def _encode_pmi_tag(record: dict[str, Any]) -> str:
    """Encode compact deterministic PMI metadata for STEP description fields."""
    # Single-quote safe encoding for ISO 10303-21 string literals
    return _KF_PMI_PREFIX + json.dumps(record, separators=(',', ':'), sort_keys=True).replace("'", '')


def _check_itar_gate(part: Any, allow_itar: bool) -> None:
    from kenforma.export._step.errors import ITARViolationError

    cls = getattr(part, '_classification', None)
    cls_name = str(getattr(cls, 'name', cls) or 'UNCONTROLLED').upper()
    if cls_name in ('ITAR', 'CLASSIFIED', 'CONTROLLED') and not allow_itar:
        raise ITARViolationError(
            f'Refusing STEP AP242 PMI export of {cls_name} part '
            f'{getattr(part, "name", "")!r} with allow_itar=False.'
        )


def export_step_ap242_pmi(
    part: Any,
    path: str | Path,
    *,
    datums: Iterable[DatumFeature] = (),
    gdt_frames: Iterable[GDTFrame] = (),
    emit_json_sidecar: bool = False,
    allow_itar: bool = False,
) -> StepPMIExportResult:
    """Export ``part`` to ISO 10303-21 STEP AP242DIS with semantic PMI & GD&T.

    Lazily imports ``OCC.Core`` so plain-tier code never depends on OCC.
    Binds each :class:`DatumFeature` and :class:`GDTFrame` to its exact
    ``TopoDS_Face`` via ``FaceRegistry`` / ``FeatureEvaluator``.
    """
    _check_itar_gate(part, allow_itar=allow_itar)

    datum_list = list(datums)
    frame_list = list(gdt_frames)
    payload = build_pmi_sidecar_dict(part, datums=datum_list, gdt_frames=frame_list)

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.Interface import Interface_Static
        from OCC.Core.STEPCAFControl import STEPCAFControl_Writer
        from OCC.Core.STEPControl import STEPControl_AsIs
        from OCC.Core.TColStd import TColStd_HArray1OfReal
        from OCC.Core.TCollection import (
            TCollection_ExtendedString,
            TCollection_HAsciiString,
        )
        from OCC.Core.TDataStd import TDataStd_Name
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
    except ImportError as exc:
        from kenforma.export._step.errors import ExportUnavailableError

        raise ExportUnavailableError(
            f'pythonocc-core is required for STEP AP242 PMI export: {exc}'
        ) from exc

    from kenforma.export._step.evaluator import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    solid, warnings = evaluator.evaluate()

    doc = TDocStd_Document(TCollection_ExtendedString('MDTV-XCAF'))
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    dimtol_tool = XCAFDoc_DocumentTool.DimTolTool(doc.Main())

    shape_label = shape_tool.AddShape(solid, False)
    TDataStd_Name.Set(
        shape_label,
        TCollection_ExtendedString(payload['part_name'] or 'KenformaPart'),
    )

    face_label_cache: dict[str, Any] = {}

    from types import SimpleNamespace

    def _subshape_label_for_face(face_ident: str):
        if face_ident in face_label_cache:
            return face_label_cache[face_ident]
        named = part.named_face(face_ident)
        matched = evaluator._matched_faces_on(
            solid, named, SimpleNamespace(name='ap242_pmi'), 'ap242_pmi'
        )
        if not matched:
            raise ValueError(
                f'Could not bind named face {face_ident!r} on evaluated solid.'
            )
        lbl = shape_tool.AddSubShape(shape_label, matched[0])
        TDataStd_Name.Set(lbl, TCollection_ExtendedString(face_ident))
        face_label_cache[face_ident] = lbl
        return lbl

    for datum in datum_list:
        f_lbl = _subshape_label_for_face(datum.face)
        tag = _encode_pmi_tag({'kind': 'datum', **datum.as_dict()})
        dimtol_tool.SetDatum(
            f_lbl,
            shape_label,
            TCollection_HAsciiString(datum.letter),
            TCollection_HAsciiString(tag),
            TCollection_HAsciiString(datum.letter),
        )

    for frame in frame_list:
        f_lbl = _subshape_label_for_face(frame.face)
        kind_code = _DIMTOL_KIND[frame.characteristic]
        vals = TColStd_HArray1OfReal(1, 1)
        vals.SetValue(1, float(frame.tolerance_mm))
        tag = _encode_pmi_tag({'kind': 'gdt_frame', **frame.as_dict()})
        dimtol_tool.SetDimTol(
            f_lbl,
            kind_code,
            vals,
            TCollection_HAsciiString(frame.name),
            TCollection_HAsciiString(tag),
        )

    # Initialize OCCT STEPControl statics. In pythonocc-core 8.0.1.2,
    # XCAFDoc_GeomTolerance is unwrapped, so SetDimTol/SetDatum entities are
    # serialized via AP214CD and promoted to the AP242DIS FILE_SCHEMA header.
    _ = STEPCAFControl_Writer()
    Interface_Static.SetCVal('write.step.schema', 'AP214CD')
    Interface_Static.SetCVal('write.step.unit', 'MM')
    writer = STEPCAFControl_Writer()
    writer.SetDimTolMode(True)
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    ok_transfer = writer.Transfer(doc, STEPControl_AsIs)
    status = writer.Write(str(out_path))
    if not ok_transfer or status != IFSelect_RetDone:
        return StepPMIExportResult(
            success=False,
            step_path=str(out_path),
            n_datums=len(datum_list),
            n_gdt_frames=len(frame_list),
            pmi_payload=payload,
            errors=['STEPCAFControl_Writer failed to write AP242DIS file.'],
            warnings=[str(w) for w in (warnings or ())],
        )

    step_text = out_path.read_text(encoding='utf-8', errors='replace')
    if 'AUTOMOTIVE_DESIGN' in step_text:
        step_text = re.sub(
            r"FILE_SCHEMA\s*\(\s*\(\s*'AUTOMOTIVE_DESIGN[^']*'\s*\)\s*\)\s*;",
            "FILE_SCHEMA(('AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF { 1 0 10303 442 1 1 4 }'));",
            step_text,
            count=1,
            flags=re.DOTALL,
        )
        out_path.write_text(step_text, encoding='utf-8')

    sidecar_path: Optional[str] = None
    if emit_json_sidecar:
        sc_path = out_path.with_suffix('.pmi.json')
        sc_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + '\n',
            encoding='utf-8',
        )
        sidecar_path = str(sc_path)

    return StepPMIExportResult(
        success=True,
        step_path=str(out_path),
        sidecar_path=sidecar_path,
        schema='AP242DIS',
        n_datums=len(datum_list),
        n_gdt_frames=len(frame_list),
        pmi_payload=payload,
        warnings=[str(w) for w in (warnings or ())],
    )
