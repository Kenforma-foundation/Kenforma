"""Live OCC B-Rep ECO Change-Impact Analyzer (Rev A vs Rev B Semantic Diff & Signed Dossier).

Compares Revision A vs Revision B OCC ``TopoDS_Shape`` solids (or pre-extracted
revision snapshots) to produce a SHA-256 sealed Engineering Change Order (ECO)
Impact Dossier:
  - Mass, volume, surface area, bounding-box & Center-of-Mass (CoM) shift deltas
  - Datum face shift / broken datum detection (planar face Z/normal stability)
  - Tooling / fixture recut classification (major envelope growth vs minor cut)
  - Embodied carbon LCA delta (`delta_co2_kg`)
  - ECO risk classification (`MINOR`, `MODERATE`, `MAJOR`) & SHA-256 seal
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class RevisionGeometrySnapshot:
    """Extracted geometric & mass snapshot for one part revision."""

    revision: str
    volume_mm3: float
    surface_area_mm2: float
    mass_kg: float
    center_of_mass_mm: tuple[float, float, float]
    bbox_size_mm: tuple[float, float, float]
    face_count: int
    datum_a_z_mm: float
    embodied_ef_kgco2e_per_kg: float = 8.2


@dataclass(frozen=True)
class ECOImpactDossier:
    """SHA-256 sealed Engineering Change Order impact report (Rev A -> Rev B)."""

    eco_id: str
    part_number: str
    rev_from: str
    rev_to: str
    mass_delta_kg: float
    mass_delta_pct: float
    volume_delta_mm3: float
    area_delta_mm2: float
    com_shift_mm: float
    face_count_delta: int
    datum_a_broken: bool
    tooling_recut_required: bool
    lca_co2_delta_kg: float
    impact_class: str
    affected_disciplines: tuple[str, ...]
    sha256_seal: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_revision_snapshot(
    shape: Any,
    *,
    revision: str,
    density_kg_m3: float = 2700.0,
    embodied_ef_kgco2e_per_kg: float = 8.2,
) -> RevisionGeometrySnapshot:
    """Extract live volume, area, mass, CoM, bbox, face count & Datum A Z from OCC."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    vol = float(vp.Mass())
    area = float(sp.Mass())
    mass = vol * 1e-9 * density_kg_m3
    com = vp.CentreOfMass()

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = (round(max(xmax - xmin, 0.0), 4), round(max(ymax - ymin, 0.0), 4), round(max(zmax - zmin, 0.0), 4))

    n_faces = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        n_faces += 1
        exp.Next()

    return RevisionGeometrySnapshot(
        revision=revision,
        volume_mm3=round(vol, 4),
        surface_area_mm2=round(area, 4),
        mass_kg=round(mass, 6),
        center_of_mass_mm=(round(float(com.X()), 4), round(float(com.Y()), 4), round(float(com.Z()), 4)),
        bbox_size_mm=dims,
        face_count=n_faces,
        datum_a_z_mm=round(float(zmin), 4),
        embodied_ef_kgco2e_per_kg=embodied_ef_kgco2e_per_kg,
    )


def analyze_eco_change_impact(
    rev_a: RevisionGeometrySnapshot,
    rev_b: RevisionGeometrySnapshot,
    *,
    eco_id: str = 'ECO-2026-001',
    part_number: str = 'KF-PN-100',
    datum_tol_mm: float = 0.05,
) -> ECOImpactDossier:
    """Compute Rev A -> Rev B semantic diff, tooling recut, LCA delta & SHA-256 seal."""
    if not eco_id.strip() or not part_number.strip():
        raise ValueError('eco_id and part_number must be non-empty.')

    dm = rev_b.mass_kg - rev_a.mass_kg
    dm_pct = (dm / max(rev_a.mass_kg, 1e-9)) * 100.0
    dv = rev_b.volume_mm3 - rev_a.volume_mm3
    da = rev_b.surface_area_mm2 - rev_a.surface_area_mm2
    com_shift = math.sqrt(
        (rev_b.center_of_mass_mm[0] - rev_a.center_of_mass_mm[0]) ** 2
        + (rev_b.center_of_mass_mm[1] - rev_a.center_of_mass_mm[1]) ** 2
        + (rev_b.center_of_mass_mm[2] - rev_a.center_of_mass_mm[2]) ** 2
    )
    df = rev_b.face_count - rev_a.face_count
    datum_broken = abs(rev_b.datum_a_z_mm - rev_a.datum_a_z_mm) > datum_tol_mm
    envelope_grew = any(b > a + 0.1 for a, b in zip(rev_a.bbox_size_mm, rev_b.bbox_size_mm))
    tooling_recut = envelope_grew or datum_broken or abs(df) >= 2
    lca_delta = dm * rev_b.embodied_ef_kgco2e_per_kg

    disciplines: list[str] = []
    if abs(dm_pct) >= 2.0 or com_shift >= 0.5:
        disciplines.append('mass_properties')
    if datum_broken:
        disciplines.append('gdt_datum_scheme')
    if tooling_recut:
        disciplines.append('cam_tooling')
    if abs(lca_delta) >= 0.05:
        disciplines.append('plm_lca')
    if not disciplines:
        disciplines.append('documentation_only')

    if datum_broken or abs(dm_pct) >= 10.0 or envelope_grew:
        impact_class = 'MAJOR'
    elif tooling_recut or abs(dm_pct) >= 2.0:
        impact_class = 'MODERATE'
    else:
        impact_class = 'MINOR'

    seal_payload = {
        'eco_id': eco_id,
        'part_number': part_number,
        'rev_from': rev_a.revision,
        'rev_to': rev_b.revision,
        'mass_delta_kg': round(dm, 6),
        'com_shift_mm': round(com_shift, 4),
        'datum_a_broken': datum_broken,
        'tooling_recut_required': tooling_recut,
        'impact_class': impact_class,
    }
    seal = hashlib.sha256(
        json.dumps(seal_payload, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()

    return ECOImpactDossier(
        eco_id=eco_id,
        part_number=part_number,
        rev_from=rev_a.revision,
        rev_to=rev_b.revision,
        mass_delta_kg=round(dm, 6),
        mass_delta_pct=round(dm_pct, 3),
        volume_delta_mm3=round(dv, 4),
        area_delta_mm2=round(da, 4),
        com_shift_mm=round(com_shift, 4),
        face_count_delta=df,
        datum_a_broken=datum_broken,
        tooling_recut_required=tooling_recut,
        lca_co2_delta_kg=round(lca_delta, 4),
        impact_class=impact_class,
        affected_disciplines=tuple(disciplines),
        sha256_seal=seal,
    )


def compare_brep_revisions_eco(
    shape_rev_a: Any,
    shape_rev_b: Any,
    *,
    eco_id: str = 'ECO-2026-001',
    part_number: str = 'KF-PN-100',
    density_kg_m3: float = 2700.0,
) -> ECOImpactDossier:
    """Compare Rev A and Rev B OCC shapes and generate a signed ECO Impact Dossier."""
    snap_a = extract_revision_snapshot(shape_rev_a, revision='A', density_kg_m3=density_kg_m3)
    snap_b = extract_revision_snapshot(shape_rev_b, revision='B', density_kg_m3=density_kg_m3)
    return analyze_eco_change_impact(snap_a, snap_b, eco_id=eco_id, part_number=part_number)
