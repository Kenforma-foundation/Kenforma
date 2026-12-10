"""Export v5: Assembly Metadata Manifest, Multi-Level BOM Flattener & PMI Summary.

Pure-Python export module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`build_assembly_manifest` — recursive hierarchical assembly traversal
   producing a deterministic flattened BOM (part number, qty rollup, unit and
   extended mass, material, supplier/rev), exact parallel-axis CG & inertia
   tensor rollup about the assembly CG, and PMI/GD&T callout summary.
2. Deterministic JSON, CSV, and Markdown manifest serializers plus
   :func:`write_assembly_manifest_bundle` writing all three files to disk.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
from typing import Any

__all__ = [
    'PMICallout',
    'AssemblyNode',
    'FlattenedBOMLine',
    'MassPropertiesRollup',
    'PMISummary',
    'AssemblyManifest',
    'build_assembly_manifest',
    'write_assembly_manifest_bundle',
]

VALID_PMI_KINDS = (
    'position', 'flatness', 'perpendicularity', 'parallelism', 'concentricity',
    'runout', 'profile', 'surface_finish', 'thread', 'dimension', 'note',
)


def _req_nonempty_str(val: Any, name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f'{name} must be a non-empty string.')
    return val.strip()


def _req_nonneg_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or out < 0.0:
        raise ValueError(f'{name} must be finite and >= 0, got {val!r}.')
    return out


def _req_tuple_floats(val: Any, length: int, name: str) -> tuple[float, ...]:
    if not isinstance(val, (tuple, list)) or len(val) != length:
        raise ValueError(f'{name} must be a sequence of {length} floats.')
    out: list[float] = []
    for x in val:
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise TypeError(f'{name} elements must be real numbers.')
        fx = float(x)
        if not math.isfinite(fx):
            raise ValueError(f'{name} elements must be finite.')
        out.append(fx)
    return tuple(out)


@dataclass(frozen=True)
class PMICallout:
    """One Product & Manufacturing Information (GD&T, finish, thread) callout."""

    callout_id: str
    kind: str
    value_str: str
    datum_refs: tuple[str, ...] = ()
    feature_ref: str = ''

    def __post_init__(self) -> None:
        _req_nonempty_str(self.callout_id, 'callout_id')
        if self.kind not in VALID_PMI_KINDS:
            raise ValueError(f'kind must be one of {VALID_PMI_KINDS}, got {self.kind!r}.')
        _req_nonempty_str(self.value_str, 'value_str')

    def to_dict(self) -> dict[str, Any]:
        return {
            'callout_id': self.callout_id,
            'kind': self.kind,
            'value_str': self.value_str,
            'datum_refs': list(self.datum_refs),
            'feature_ref': self.feature_ref,
        }


@dataclass(frozen=True)
class AssemblyNode:
    """Leaf component or hierarchical subassembly node in an assembly tree.

    ``inertia_kg_mm2`` is the symmetric 6-tuple ``(Ixx, Iyy, Izz, Ixy, Ixz, Iyz)``
    about the part's own CG in assembly coordinates, using the standard product
    of inertia sign convention ``Ixy = -integral(x * y dm)``.
    """

    part_number: str
    name: str
    revision: str = 'A'
    material: str = 'Al 6061-T6'
    supplier: str = 'Internal'
    unit_mass_kg: float = 0.0
    cg_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    inertia_kg_mm2: tuple[float, float, float, float, float, float] = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    quantity: int = 1
    children: tuple[AssemblyNode, ...] = ()
    pmi_callouts: tuple[PMICallout, ...] = ()

    def __post_init__(self) -> None:
        _req_nonempty_str(self.part_number, 'part_number')
        _req_nonempty_str(self.name, 'name')
        _req_nonempty_str(self.revision, 'revision')
        _req_nonneg_float(self.unit_mass_kg, 'unit_mass_kg')
        _req_tuple_floats(self.cg_mm, 3, 'cg_mm')
        inert = _req_tuple_floats(self.inertia_kg_mm2, 6, 'inertia_kg_mm2')
        if inert[0] < 0.0 or inert[1] < 0.0 or inert[2] < 0.0:
            raise ValueError('Principal diagonal inertias (Ixx, Iyy, Izz) must be >= 0.')
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int) or self.quantity < 1:
            raise ValueError(f'quantity must be an integer >= 1, got {self.quantity!r}.')
        if not all(isinstance(c, AssemblyNode) for c in self.children):
            raise TypeError('children must contain AssemblyNode instances.')
        if not all(isinstance(p, PMICallout) for p in self.pmi_callouts):
            raise TypeError('pmi_callouts must contain PMICallout instances.')

    @property
    def is_leaf(self) -> bool:
        return len(self.children) == 0


@dataclass(frozen=True)
class FlattenedBOMLine:
    """One aggregated part-number line in a flattened multi-level BOM."""

    part_number: str
    name: str
    revision: str
    material: str
    supplier: str
    total_qty: int
    unit_mass_kg: float
    extended_mass_kg: float
    pmi_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'name': self.name,
            'revision': self.revision,
            'material': self.material,
            'supplier': self.supplier,
            'total_qty': self.total_qty,
            'unit_mass_kg': round(self.unit_mass_kg, 6),
            'extended_mass_kg': round(self.extended_mass_kg, 6),
            'pmi_count': self.pmi_count,
        }


@dataclass(frozen=True)
class MassPropertiesRollup:
    """Assembly total mass, CG, and parallel-axis inertia tensor about CG."""

    total_mass_kg: float
    cg_mm: tuple[float, float, float]
    inertia_about_cg_kg_mm2: tuple[float, float, float, float, float, float]
    leaf_instance_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'total_mass_kg': round(self.total_mass_kg, 6),
            'cg_mm': [round(v, 6) for v in self.cg_mm],
            'inertia_about_cg_kg_mm2': [round(v, 6) for v in self.inertia_about_cg_kg_mm2],
            'leaf_instance_count': self.leaf_instance_count,
        }


@dataclass(frozen=True)
class PMISummary:
    """Aggregated PMI / GD&T callout counts by kind and by part number."""

    total_callouts: int
    counts_by_kind: dict[str, int]
    callouts_by_part: dict[str, tuple[PMICallout, ...]]

    def to_dict(self) -> dict[str, Any]:
        return {
            'total_callouts': self.total_callouts,
            'counts_by_kind': dict(sorted(self.counts_by_kind.items())),
            'callouts_by_part': {
                pn: [c.to_dict() for c in callouts]
                for pn, callouts in sorted(self.callouts_by_part.items())
            },
        }


@dataclass(frozen=True)
class AssemblyManifest:
    """Deterministic assembly metadata manifest with JSON, CSV, and Markdown exporters."""

    assembly_part_number: str
    assembly_name: str
    revision: str
    bom_lines: tuple[FlattenedBOMLine, ...]
    mass_properties: MassPropertiesRollup
    pmi_summary: PMISummary

    def to_dict(self) -> dict[str, Any]:
        return {
            'assembly_part_number': self.assembly_part_number,
            'assembly_name': self.assembly_name,
            'revision': self.revision,
            'bom_lines': [b.to_dict() for b in self.bom_lines],
            'mass_properties': self.mass_properties.to_dict(),
            'pmi_summary': self.pmi_summary.to_dict(),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True) + '\n'

    def to_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator='\n')
        writer.writerow([
            'part_number', 'name', 'revision', 'material', 'supplier',
            'total_qty', 'unit_mass_kg', 'extended_mass_kg', 'pmi_count',
        ])
        for line in self.bom_lines:
            writer.writerow([
                line.part_number, line.name, line.revision, line.material, line.supplier,
                line.total_qty, f'{line.unit_mass_kg:.6f}', f'{line.extended_mass_kg:.6f}',
                line.pmi_count,
            ])
        return buf.getvalue()

    def to_markdown(self) -> str:
        mp = self.mass_properties
        lines = [
            f'# Assembly Manifest: {self.assembly_part_number} — {self.assembly_name} (Rev {self.revision})',
            '',
            '## Mass Properties',
            f'- **Total Mass:** {mp.total_mass_kg:.4f} kg ({mp.leaf_instance_count} leaf instances)',
            f'- **CG (mm):** ({mp.cg_mm[0]:.3f}, {mp.cg_mm[1]:.3f}, {mp.cg_mm[2]:.3f})',
            f'- **Inertia about CG (kg·mm²):** Ixx={mp.inertia_about_cg_kg_mm2[0]:.2f}, '
            f'Iyy={mp.inertia_about_cg_kg_mm2[1]:.2f}, Izz={mp.inertia_about_cg_kg_mm2[2]:.2f}',
            '',
            '## Flattened BOM',
            '| Part Number | Name | Rev | Material | Supplier | Qty | Unit (kg) | Ext (kg) | PMI |',
            '| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |',
        ]
        for b in self.bom_lines:
            lines.append(
                f'| {b.part_number} | {b.name} | {b.revision} | {b.material} | {b.supplier} '
                f'| {b.total_qty} | {b.unit_mass_kg:.4f} | {b.extended_mass_kg:.4f} | {b.pmi_count} |'
            )
        lines.append('')
        lines.append(f'## PMI Summary ({self.pmi_summary.total_callouts} callouts)')
        for kind, cnt in sorted(self.pmi_summary.counts_by_kind.items()):
            lines.append(f'- `{kind}`: {cnt}')
        return '\n'.join(lines) + '\n'


def build_assembly_manifest(root: AssemblyNode) -> AssemblyManifest:
    """Flatten a hierarchical assembly tree into BOM, parallel-axis mass props & PMI."""
    if not isinstance(root, AssemblyNode):
        raise TypeError(f'root must be AssemblyNode, got {type(root).__name__}.')

    leaf_instances: list[tuple[AssemblyNode, int]] = []
    pmi_by_part: dict[str, dict[str, PMICallout]] = {}

    def _walk(node: AssemblyNode, mult: int) -> None:
        eff_qty = mult * node.quantity
        if node.pmi_callouts:
            bucket = pmi_by_part.setdefault(node.part_number, {})
            for c in node.pmi_callouts:
                bucket[c.callout_id] = c
        if node.is_leaf:
            leaf_instances.append((node, eff_qty))
            return
        for child in node.children:
            _walk(child, eff_qty)

    _walk(root, 1)

    # Flattened BOM rollup by part_number
    bom_acc: dict[str, tuple[AssemblyNode, int]] = {}
    for leaf, qty in leaf_instances:
        if leaf.part_number in bom_acc:
            prev_node, prev_qty = bom_acc[leaf.part_number]
            bom_acc[leaf.part_number] = (prev_node, prev_qty + qty)
        else:
            bom_acc[leaf.part_number] = (leaf, qty)

    bom_lines: list[FlattenedBOMLine] = []
    for pn in sorted(bom_acc.keys()):
        node, total_qty = bom_acc[pn]
        pmi_cnt = len(pmi_by_part.get(pn, {}))
        bom_lines.append(FlattenedBOMLine(
            part_number=pn, name=node.name, revision=node.revision,
            material=node.material, supplier=node.supplier, total_qty=total_qty,
            unit_mass_kg=node.unit_mass_kg, extended_mass_kg=node.unit_mass_kg * total_qty,
            pmi_count=pmi_cnt,
        ))

    # Parallel-axis CG & inertia rollup
    total_mass = sum(leaf.unit_mass_kg * qty for leaf, qty in leaf_instances)
    total_instances = sum(qty for _, qty in leaf_instances)
    if total_mass > 0.0:
        cg_x = sum(leaf.unit_mass_kg * qty * leaf.cg_mm[0] for leaf, qty in leaf_instances) / total_mass
        cg_y = sum(leaf.unit_mass_kg * qty * leaf.cg_mm[1] for leaf, qty in leaf_instances) / total_mass
        cg_z = sum(leaf.unit_mass_kg * qty * leaf.cg_mm[2] for leaf, qty in leaf_instances) / total_mass
    else:
        cg_x = cg_y = cg_z = 0.0

    ixx = iyy = izz = ixy = ixz = iyz = 0.0
    for leaf, qty in leaf_instances:
        m_tot = leaf.unit_mass_kg * qty
        dx = leaf.cg_mm[0] - cg_x
        dy = leaf.cg_mm[1] - cg_y
        dz = leaf.cg_mm[2] - cg_z
        l_xx, l_yy, l_zz, l_xy, l_xz, l_yz = leaf.inertia_kg_mm2
        ixx += qty * l_xx + m_tot * (dy * dy + dz * dz)
        iyy += qty * l_yy + m_tot * (dx * dx + dz * dz)
        izz += qty * l_zz + m_tot * (dx * dx + dy * dy)
        ixy += qty * l_xy - m_tot * dx * dy
        ixz += qty * l_xz - m_tot * dx * dz
        iyz += qty * l_yz - m_tot * dy * dz

    mass_props = MassPropertiesRollup(
        total_mass_kg=total_mass,
        cg_mm=(cg_x, cg_y, cg_z),
        inertia_about_cg_kg_mm2=(ixx, iyy, izz, ixy, ixz, iyz),
        leaf_instance_count=total_instances,
    )

    counts_by_kind: dict[str, int] = {}
    frozen_pmi: dict[str, tuple[PMICallout, ...]] = {}
    total_pmi = 0
    for pn in sorted(pmi_by_part.keys()):
        ordered = tuple(pmi_by_part[pn][cid] for cid in sorted(pmi_by_part[pn].keys()))
        frozen_pmi[pn] = ordered
        for c in ordered:
            counts_by_kind[c.kind] = counts_by_kind.get(c.kind, 0) + 1
            total_pmi += 1

    return AssemblyManifest(
        assembly_part_number=root.part_number,
        assembly_name=root.name,
        revision=root.revision,
        bom_lines=tuple(bom_lines),
        mass_properties=mass_props,
        pmi_summary=PMISummary(total_pmi, counts_by_kind, frozen_pmi),
    )


def write_assembly_manifest_bundle(manifest: AssemblyManifest, out_dir: str | Path) -> dict[str, Path]:
    """Write deterministic ``manifest.json``, ``bom.csv``, and ``manifest.md`` files."""
    if not isinstance(manifest, AssemblyManifest):
        raise TypeError(f'manifest must be AssemblyManifest, got {type(manifest).__name__}.')
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    p_json = dest / 'manifest.json'
    p_csv = dest / 'bom.csv'
    p_md = dest / 'manifest.md'
    p_json.write_text(manifest.to_json(), encoding='utf-8')
    p_csv.write_text(manifest.to_csv(), encoding='utf-8')
    p_md.write_text(manifest.to_markdown(), encoding='utf-8')
    return {'json': p_json, 'csv': p_csv, 'markdown': p_md}
