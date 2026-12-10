"""PLMXML lightweight assembly-structure exporter and round-trip parser.

Exports Siemens/ISO PLMXML 6.0 assembly product structure with 4x4 transforms,
3D bounding boxes, JT/STEP representation references, and PMI metadata, plus
a deterministic XML parser and SHA-256 manifest.
"""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Sequence

Vec3 = tuple[float, float, float]
_NS = "http://www.plmxml.org/Schemas/PLMXMLSchema"
_IDENTITY_4X4: tuple[float, ...] = (
    1.0, 0.0, 0.0, 0.0,
    0.0, 1.0, 0.0, 0.0,
    0.0, 0.0, 1.0, 0.0,
    0.0, 0.0, 0.0, 1.0,
)


@dataclass(frozen=True)
class PlmXmlPartSpec:
    """Product revision entry in a lightweight PLMXML assembly."""

    part_id: str
    name: str
    revision: str = "A"
    material: str = "Al-6061-T6"
    mass_kg: float = 0.5
    bbox_min_mm: Vec3 = (0.0, 0.0, 0.0)
    bbox_max_mm: Vec3 = (50.0, 50.0, 50.0)
    representation_uri: str = ""
    pmi_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.part_id or not self.name:
            raise ValueError("part_id and name must be non-empty.")
        if self.mass_kg < 0.0:
            raise ValueError("mass_kg must be non-negative.")


@dataclass(frozen=True)
class PlmXmlInstanceSpec:
    """Assembly occurrence referencing a PlmXmlPartSpec with a 4x4 transform."""

    instance_id: str
    part_id: str
    name: str
    transform_4x4: tuple[float, ...] = _IDENTITY_4X4
    child_instance_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.transform_4x4) != 16:
            raise ValueError("transform_4x4 must contain exactly 16 floats.")


@dataclass(frozen=True)
class PlmXmlExportResult:
    """Serialized PLMXML 6.0 XML document and summary counts."""

    xml_text: str
    part_count: int
    instance_count: int
    total_pmi_refs: int
    total_mass_kg: float
    sha256: str


@dataclass(frozen=True)
class PlmXmlParsedSummary:
    """Round-trip parsed summary of a PLMXML 6.0 document."""

    schema_version: str
    part_ids: tuple[str, ...]
    instance_ids: tuple[str, ...]
    pmi_refs: tuple[str, ...]
    representation_uris: tuple[str, ...]
    total_mass_kg: float


def export_lightweight_plmxml(
    parts: Sequence[PlmXmlPartSpec],
    instances: Sequence[PlmXmlInstanceSpec],
    root_instance_id: str,
    author: str = "Kenforma",
) -> PlmXmlExportResult:
    """Export a lightweight PLMXML 6.0 assembly structure."""
    if not parts or not instances:
        raise ValueError("parts and instances must be non-empty.")
    part_map = {p.part_id: p for p in parts}
    inst_map = {i.instance_id: i for i in instances}
    if root_instance_id not in inst_map:
        raise ValueError(f"Unknown root_instance_id: {root_instance_id!r}")

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<PLMXML xmlns="{_NS}" schemaVersion="6" author="{author}" date="2026-01-01" time="00:00:00">',
        f'  <Header id="hdr1" traverseRootRefs="#{root_instance_id}"/>',
        '  <ProductDef id="pd1">',
        f'    <InstanceGraph id="ig1" rootRefs="#{root_instance_id}">',
    ]

    for p in parts:
        bb = (
            f"{p.bbox_min_mm[0]:.4f} {p.bbox_min_mm[1]:.4f} {p.bbox_min_mm[2]:.4f} "
            f"{p.bbox_max_mm[0]:.4f} {p.bbox_max_mm[1]:.4f} {p.bbox_max_mm[2]:.4f}"
        )
        lines.append(
            f'      <ProductRevision id="{p.part_id}" name="{p.name}" revision="{p.revision}">'
        )
        lines.append(f'        <Bound id="bb_{p.part_id}" values="{bb}"/>')
        if p.representation_uri:
            lines.append(
                f'        <Representation id="rep_{p.part_id}" format="JT" location="{p.representation_uri}"/>'
            )
        lines.append(f'        <UserData id="ud_{p.part_id}">')
        lines.append(f'          <UserValue title="material" value="{p.material}"/>')
        lines.append(f'          <UserValue title="mass_kg" value="{p.mass_kg:.6f}"/>')
        for pmi in p.pmi_refs:
            lines.append(f'          <UserValue title="pmi_ref" value="{pmi}"/>')
        lines.append("        </UserData>")
        lines.append("      </ProductRevision>")

    total_mass = 0.0
    for inst in instances:
        if inst.part_id not in part_map:
            raise ValueError(f"Instance {inst.instance_id!r} references unknown part_id {inst.part_id!r}")
        total_mass += part_map[inst.part_id].mass_kg
        child_attr = ""
        if inst.child_instance_ids:
            refs = " ".join(f"#{cid}" for cid in inst.child_instance_ids)
            child_attr = f' instanceRefs="{refs}"'
        t_str = " ".join(f"{v:.6f}" for v in inst.transform_4x4)
        lines.append(
            f'      <ProductInstance id="{inst.instance_id}" name="{inst.name}" '
            f'partRef="#{inst.part_id}"{child_attr}>'
        )
        lines.append(f'        <Transform id="xf_{inst.instance_id}">{t_str}</Transform>')
        lines.append("      </ProductInstance>")

    lines.extend([
        "    </InstanceGraph>",
        "  </ProductDef>",
        "</PLMXML>\n",
    ])
    xml_text = "\n".join(lines)
    digest = hashlib.sha256(xml_text.encode("utf-8")).hexdigest()

    return PlmXmlExportResult(
        xml_text=xml_text,
        part_count=len(parts),
        instance_count=len(instances),
        total_pmi_refs=sum(len(p.pmi_refs) for p in parts),
        total_mass_kg=total_mass,
        sha256=digest,
    )


def parse_lightweight_plmxml(xml_text: str) -> PlmXmlParsedSummary:
    """Parse and validate a PLMXML 6.0 assembly document."""
    root = ET.fromstring(xml_text)
    schema_ver = root.attrib.get("schemaVersion", "")
    if not schema_ver:
        raise ValueError("Missing PLMXML schemaVersion attribute.")

    ns = {"p": _NS}
    part_ids: list[str] = []
    part_mass: dict[str, float] = {}
    pmi_refs: list[str] = []
    rep_uris: list[str] = []

    for pr in root.findall(".//p:ProductRevision", ns):
        pid = pr.attrib["id"]
        part_ids.append(pid)
        for rep in pr.findall("./p:Representation", ns):
            loc = rep.attrib.get("location")
            if loc:
                rep_uris.append(loc)
        for uv in pr.findall("./p:UserData/p:UserValue", ns):
            title = uv.attrib.get("title", "")
            val = uv.attrib.get("value", "")
            if title == "mass_kg":
                part_mass[pid] = float(val)
            elif title == "pmi_ref":
                pmi_refs.append(val)

    inst_ids: list[str] = []
    total_mass = 0.0
    for pi in root.findall(".//p:ProductInstance", ns):
        inst_ids.append(pi.attrib["id"])
        pref = pi.attrib.get("partRef", "").lstrip("#")
        total_mass += part_mass.get(pref, 0.0)

    return PlmXmlParsedSummary(
        schema_version=schema_ver,
        part_ids=tuple(part_ids),
        instance_ids=tuple(inst_ids),
        pmi_refs=tuple(pmi_refs),
        representation_uris=tuple(rep_uris),
        total_mass_kg=total_mass,
    )
