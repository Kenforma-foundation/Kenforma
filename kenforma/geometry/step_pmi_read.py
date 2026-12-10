"""
kenforma.geometry.step_pmi_read
===============================
Round-trip reader for ISO 10303-21 STEP AP242DIS PMI / GD&T entities.

Lives under ``kenforma.geometry`` (alongside S1 STEP readers) so
``kenforma.export._step`` stays strictly write-only. All ``OCC.Core``
imports are lazily guarded inside :func:`read_step_pmi`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any


@dataclass
class StepPMIReadResult:
    """Round-trip PMI data extracted by :func:`read_step_pmi`."""

    schema: str
    datums: list[dict[str, Any]] = field(default_factory=list)
    gdt_frames: list[dict[str, Any]] = field(default_factory=list)
    n_xcaf_dimtols: int = 0
    step_tolerance_entities: list[str] = field(default_factory=list)


def _extract_step_schema(step_text: str) -> str:
    m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", step_text, re.DOTALL)
    return m.group(1) if m else 'UNKNOWN'


def _extract_step_tolerance_entities(step_text: str) -> list[str]:
    found = re.findall(r'\b([A-Z_]+_TOLERANCE)\s*\(', step_text)
    return sorted(set(found))


def _extract_embedded_pmi_records(step_text: str) -> tuple[list[dict], list[dict]]:
    """Decode ``KF_PMI|...`` metadata payloads from STEP string literals."""
    unfolded = re.sub(r'\r?\n', '', step_text)
    datums: list[dict] = []
    frames: list[dict] = []
    seen_datums: set[str] = set()
    seen_frames: set[str] = set()

    for m in re.finditer(r"'KF_PMI\|(\{[^']*\})'", unfolded):
        raw_json = m.group(1)
        try:
            rec = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        kind = rec.get('kind')
        if kind == 'datum':
            key = f"{rec.get('letter')}:{rec.get('face')}"
            if key not in seen_datums:
                seen_datums.add(key)
                datums.append({k: v for k, v in rec.items() if k != 'kind'})
        elif kind == 'gdt_frame':
            key = f"{rec.get('name')}:{rec.get('characteristic')}:{rec.get('face')}"
            if key not in seen_frames:
                seen_frames.add(key)
                frames.append({k: v for k, v in rec.items() if k != 'kind'})

    return datums, frames


def read_step_pmi(path: str | Path) -> StepPMIReadResult:
    """Read back STEP AP242 PMI datums and GD&T frames from ``path``.

    Uses OCCT ``STEPCAFControl_Reader`` (when available) to verify XCAF
    DimTol entities AND decodes the ISO 10303-21 AP242 tolerance entities
    and ``KF_PMI`` semantic payloads.
    """
    step_path = Path(path)
    if not step_path.is_file():
        raise FileNotFoundError(f'STEP file not found: {step_path}')

    step_text = step_path.read_text(encoding='utf-8', errors='replace')
    schema = _extract_step_schema(step_text)
    tol_entities = _extract_step_tolerance_entities(step_text)
    datums, frames = _extract_embedded_pmi_records(step_text)

    n_xcaf_dimtols = 0
    try:
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.TCollection import TCollection_ExtendedString
        from OCC.Core.TDF import TDF_LabelSequence
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

        doc = TDocStd_Document(TCollection_ExtendedString('MDTV-XCAF'))
        reader = STEPCAFControl_Reader()
        reader.SetGDTMode(True)
        reader.SetNameMode(True)
        if reader.ReadFile(str(step_path)) == IFSelect_RetDone and reader.Transfer(doc):
            dt = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
            tseq = TDF_LabelSequence()
            dt.GetDimTolLabels(tseq)
            gseq = TDF_LabelSequence()
            dt.GetGeomToleranceLabels(gseq)
            n_xcaf_dimtols = int(tseq.Length()) + int(gseq.Length())
    except ImportError:
        pass

    return StepPMIReadResult(
        schema=schema,
        datums=datums,
        gdt_frames=frames,
        n_xcaf_dimtols=n_xcaf_dimtols,
        step_tolerance_entities=tol_entities,
    )
