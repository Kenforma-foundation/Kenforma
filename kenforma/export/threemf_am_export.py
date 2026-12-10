"""3MF Core + Production + Beam-Lattice additive manufacturing exporter & parser.

Generates deterministic OPC/ZIP 3MF archives conforming to the 3MF Core 1.2.3,
Production Extension (UUIDs), and Beam-Lattice Extension specifications, with
a built-in round-trip ZIP/XML verifier.
"""

from __future__ import annotations

import hashlib
import io
import uuid
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from typing import Sequence

Vec3 = tuple[float, float, float]

_NS_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
_NS_PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
_NS_BEAM = "http://schemas.microsoft.com/3dmanufacturing/beamlattice/2017/02"
_FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


@dataclass(frozen=True)
class ThreeMFMaterial:
    """Base material entry for a 3MF archive."""

    name: str
    display_color_hex: str = "#B0B8C0FF"


@dataclass(frozen=True)
class ThreeMFMeshObject:
    """Triangle mesh object in a 3MF resource library."""

    object_id: int
    name: str
    vertices: tuple[Vec3, ...]
    triangles: tuple[tuple[int, int, int], ...]
    material_index: int = 0
    object_uuid: str | None = None

    def __post_init__(self) -> None:
        if self.object_id < 1:
            raise ValueError("object_id must be >= 1.")
        if not self.vertices or not self.triangles:
            raise ValueError("Mesh object requires non-empty vertices and triangles.")


@dataclass(frozen=True)
class BeamLatticeObject:
    """3MF Beam-Lattice extension object (nodes + tapered cylindrical struts)."""

    object_id: int
    name: str
    nodes: tuple[Vec3, ...]
    beams: tuple[tuple[int, int, float, float], ...]
    default_radius_mm: float = 0.5
    min_length_mm: float = 0.01
    cap_mode: str = "sphere"
    object_uuid: str | None = None

    def __post_init__(self) -> None:
        if self.object_id < 1:
            raise ValueError("object_id must be >= 1.")
        if not self.nodes or not self.beams:
            raise ValueError("BeamLatticeObject requires non-empty nodes and beams.")
        if self.cap_mode not in ("sphere", "hemisphere", "butt"):
            raise ValueError(f"Unsupported cap_mode: {self.cap_mode!r}")


@dataclass(frozen=True)
class ThreeMFBuildItem:
    """Build-plate placement item referencing a resource object."""

    object_id: int
    part_number: str = ""
    transform_3x4: tuple[float, ...] | None = None
    item_uuid: str | None = None

    def __post_init__(self) -> None:
        if self.transform_3x4 is not None and len(self.transform_3x4) != 12:
            raise ValueError("transform_3x4 must have exactly 12 floats.")


@dataclass(frozen=True)
class ThreeMFExportResult:
    """Serialized 3MF archive bytes and summary metrics."""

    archive_bytes: bytes
    model_xml: str
    object_count: int
    total_triangles: int
    total_beams: int
    build_item_count: int
    sha256: str


@dataclass(frozen=True)
class ThreeMFParsedArchive:
    """Round-trip parsed summary of a 3MF ZIP/XML archive."""

    unit: str
    object_ids: tuple[int, ...]
    total_vertices: int
    total_triangles: int
    total_beams: int
    build_item_count: int
    production_uuids: tuple[str, ...]
    has_beam_lattice: bool


def _deterministic_uuid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"kenforma:3mf:{seed}"))


def _build_content_types_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        "</Types>\n"
    )


def _build_rels_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        "</Relationships>\n"
    )


def export_3mf_archive(
    mesh_objects: Sequence[ThreeMFMeshObject],
    build_items: Sequence[ThreeMFBuildItem],
    materials: Sequence[ThreeMFMaterial] = (),
    beam_lattices: Sequence[BeamLatticeObject] = (),
    unit: str = "millimeter",
) -> ThreeMFExportResult:
    """Serialize mesh + beam-lattice objects into a deterministic 3MF ZIP archive."""
    if not mesh_objects and not beam_lattices:
        raise ValueError("At least one mesh or beam-lattice object is required.")
    if not build_items:
        raise ValueError("At least one build item is required.")
    if unit not in ("micron", "millimeter", "centimeter", "inch", "foot", "meter"):
        raise ValueError(f"Unsupported 3MF unit: {unit!r}")

    mat_list = list(materials) or [ThreeMFMaterial("Ti-6Al-4V", "#9BA3AEFF")]
    req_ext = ["p"] + (["b"] if beam_lattices else [])
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<model unit="{unit}" xml:lang="en-US" '
            f'xmlns="{_NS_CORE}" xmlns:p="{_NS_PROD}" xmlns:b="{_NS_BEAM}" '
            f'requiredextensions="{" ".join(req_ext)}">'
        ),
        '  <metadata name="Application">Kenforma 3MF AM Exporter</metadata>',
        "  <resources>",
        '    <basematerials id="9000">',
    ]
    for mat in mat_list:
        lines.append(f'      <base name="{mat.name}" displaycolor="{mat.display_color_hex}"/>')
    lines.append("    </basematerials>")

    total_tris = 0
    for obj in mesh_objects:
        ouuid = obj.object_uuid or _deterministic_uuid(f"mesh:{obj.object_id}:{obj.name}")
        lines.append(
            f'    <object id="{obj.object_id}" name="{obj.name}" type="model" '
            f'pid="9000" pindex="{obj.material_index}" p:UUID="{ouuid}">'
        )
        lines.append("      <mesh>")
        lines.append("        <vertices>")
        for x, y, z in obj.vertices:
            lines.append(f'          <vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>')
        lines.append("        </vertices>")
        lines.append("        <triangles>")
        for v1, v2, v3 in obj.triangles:
            lines.append(f'          <triangle v1="{v1}" v2="{v2}" v3="{v3}"/>')
        total_tris += len(obj.triangles)
        lines.append("        </triangles>")
        lines.append("      </mesh>")
        lines.append("    </object>")

    total_beams = 0
    for lat in beam_lattices:
        luuid = lat.object_uuid or _deterministic_uuid(f"lattice:{lat.object_id}:{lat.name}")
        lines.append(
            f'    <object id="{lat.object_id}" name="{lat.name}" type="model" p:UUID="{luuid}">'
        )
        lines.append("      <mesh>")
        lines.append("        <vertices>")
        for x, y, z in lat.nodes:
            lines.append(f'          <vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>')
        lines.append("        </vertices>")
        lines.append(
            f'        <b:beamlattice minlength="{lat.min_length_mm:.6f}" '
            f'radius="{lat.default_radius_mm:.6f}" cap="{lat.cap_mode}">'
        )
        lines.append("          <b:beams>")
        for v1, v2, r1, r2 in lat.beams:
            lines.append(f'            <b:beam v1="{v1}" v2="{v2}" r1="{r1:.6f}" r2="{r2:.6f}"/>')
        total_beams += len(lat.beams)
        lines.append("          </b:beams>")
        lines.append("        </b:beamlattice>")
        lines.append("      </mesh>")
        lines.append("    </object>")

    lines.append("  </resources>")
    build_uuid = _deterministic_uuid(f"build:{len(build_items)}")
    lines.append(f'  <build p:UUID="{build_uuid}">')
    for idx, item in enumerate(build_items):
        iuuid = item.item_uuid or _deterministic_uuid(f"item:{idx}:{item.object_id}")
        attrs = [f'objectid="{item.object_id}"', f'p:UUID="{iuuid}"']
        if item.part_number:
            attrs.append(f'partnumber="{item.part_number}"')
        if item.transform_3x4 is not None:
            t_str = " ".join(f"{v:.6f}" for v in item.transform_3x4)
            attrs.append(f'transform="{t_str}"')
        lines.append(f'    <item {" ".join(attrs)}/>')
    lines.append("  </build>")
    lines.append("</model>\n")
    model_xml = "\n".join(lines)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, content in (
            ("[Content_Types].xml", _build_content_types_xml()),
            ("_rels/.rels", _build_rels_xml()),
            ("3D/3dmodel.model", model_xml),
        ):
            zi = zipfile.ZipInfo(filename=arcname, date_time=_FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, content.encode("utf-8"))

    archive_bytes = buf.getvalue()
    digest = hashlib.sha256(archive_bytes).hexdigest()
    return ThreeMFExportResult(
        archive_bytes=archive_bytes,
        model_xml=model_xml,
        object_count=len(mesh_objects) + len(beam_lattices),
        total_triangles=total_tris,
        total_beams=total_beams,
        build_item_count=len(build_items),
        sha256=digest,
    )


def parse_3mf_archive(archive_bytes: bytes) -> ThreeMFParsedArchive:
    """Parse and validate a 3MF ZIP/XML archive."""
    with zipfile.ZipFile(io.BytesIO(archive_bytes), mode="r") as zf:
        names = set(zf.namelist())
        if "3D/3dmodel.model" not in names or "[Content_Types].xml" not in names:
            raise ValueError("Invalid 3MF archive: missing required OPC parts.")
        xml_bytes = zf.read("3D/3dmodel.model")

    root = ET.fromstring(xml_bytes)
    unit = root.attrib.get("unit", "millimeter")
    uuids: list[str] = []
    obj_ids: list[int] = []
    total_verts = 0
    total_tris = 0
    total_beams = 0
    has_beam = False

    ns = {"c": _NS_CORE, "b": _NS_BEAM}
    for obj in root.findall("./c:resources/c:object", ns):
        obj_ids.append(int(obj.attrib["id"]))
        u = obj.attrib.get(f"{{{_NS_PROD}}}UUID")
        if u:
            uuids.append(u)
        total_verts += len(obj.findall("./c:mesh/c:vertices/c:vertex", ns))
        total_tris += len(obj.findall("./c:mesh/c:triangles/c:triangle", ns))
        beams = obj.findall("./c:mesh/b:beamlattice/b:beams/b:beam", ns)
        if beams:
            has_beam = True
            total_beams += len(beams)

    items = root.findall("./c:build/c:item", ns)
    for it in items:
        u = it.attrib.get(f"{{{_NS_PROD}}}UUID")
        if u:
            uuids.append(u)

    return ThreeMFParsedArchive(
        unit=unit,
        object_ids=tuple(obj_ids),
        total_vertices=total_verts,
        total_triangles=total_tris,
        total_beams=total_beams,
        build_item_count=len(items),
        production_uuids=tuple(uuids),
        has_beam_lattice=has_beam,
    )
