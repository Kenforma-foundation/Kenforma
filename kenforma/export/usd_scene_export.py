"""OpenUSD (.usda) ASCII scene-graph exporter and round-trip parser.

Exports hierarchical Xform assemblies, indexed Mesh prims, PBR UsdPreviewSurface
materials, and prototype instancing (`instanceable = true` + `references`),
with a zero-dependency round-trip `.usda` parser and SHA-256 manifest.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Sequence

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class UsdPreviewMaterial:
    """UsdPreviewSurface PBR material parameters."""

    name: str
    diffuse_rgb: Vec3 = (0.75, 0.78, 0.82)
    metallic: float = 0.85
    roughness: float = 0.28


@dataclass(frozen=True)
class UsdMeshPrototype:
    """Indexed triangle/polygon mesh prototype referenced by scene instances."""

    proto_id: str
    points_mm: tuple[Vec3, ...]
    face_vertex_counts: tuple[int, ...]
    face_vertex_indices: tuple[int, ...]
    material_name: str

    def __post_init__(self) -> None:
        if not self.proto_id or not self.points_mm or not self.face_vertex_counts:
            raise ValueError("UsdMeshPrototype requires non-empty proto_id, points, and faces.")
        if sum(self.face_vertex_counts) != len(self.face_vertex_indices):
            raise ValueError("sum(face_vertex_counts) must equal len(face_vertex_indices).")


@dataclass(frozen=True)
class UsdXformNode:
    """Hierarchical OpenUSD Xform node with optional instanced prototype reference."""

    name: str
    translation_mm: Vec3 = (0.0, 0.0, 0.0)
    rotation_xyz_deg: Vec3 = (0.0, 0.0, 0.0)
    scale: Vec3 = (1.0, 1.0, 1.0)
    prototype_id: str | None = None
    children: tuple[UsdXformNode, ...] = ()


@dataclass(frozen=True)
class UsdExportResult:
    """Serialized `.usda` ASCII document and scene counts."""

    usda_text: str
    material_count: int
    prototype_count: int
    instance_count: int
    xform_count: int
    sha256: str


@dataclass(frozen=True)
class UsdParsedSummary:
    """Round-trip parsed summary of a `.usda` ASCII file."""

    version: str
    up_axis: str
    meters_per_unit: float
    material_names: tuple[str, ...]
    mesh_names: tuple[str, ...]
    xform_names: tuple[str, ...]
    instanceable_count: int


def _fmt_vec3(v: Vec3) -> str:
    return f"({v[0]:.6f}, {v[1]:.6f}, {v[2]:.6f})"


def _sanitize_prim(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_]", "_", name.strip())
    if not clean or clean[0].isdigit():
        clean = "P_" + clean
    return clean


def export_usda_scene(
    root_nodes: Sequence[UsdXformNode],
    prototypes: Sequence[UsdMeshPrototype],
    materials: Sequence[UsdPreviewMaterial],
    default_prim: str = "KenformaAssembly",
    up_axis: str = "Z",
    meters_per_unit: float = 0.001,
) -> UsdExportResult:
    """Serialize a hierarchical CAD assembly to OpenUSD `.usda` ASCII format."""
    if not root_nodes or not prototypes or not materials:
        raise ValueError("root_nodes, prototypes, and materials must all be non-empty.")
    if up_axis not in ("Y", "Z"):
        raise ValueError("up_axis must be 'Y' or 'Z'.")

    mat_names = {m.name for m in materials}
    proto_ids = {p.proto_id for p in prototypes}
    root_prim = _sanitize_prim(default_prim)

    lines: list[str] = [
        "#usda 1.0",
        "(",
        f'    defaultPrim = "{root_prim}"',
        f"    metersPerUnit = {meters_per_unit}",
        f'    upAxis = "{up_axis}"',
        '    doc = "Exported by Kenforma OpenUSD Scene Exporter"',
        ")",
        "",
        f'def Xform "{root_prim}"',
        "{",
        '    def Scope "Materials"',
        "    {",
    ]

    for m in materials:
        mn = _sanitize_prim(m.name)
        lines.extend([
            f'        def Material "{mn}"',
            "        {",
            f'            token outputs:surface.connect = </{root_prim}/Materials/{mn}/PreviewSurface.outputs:surface>',
            '            def Shader "PreviewSurface"',
            "            {",
            '                uniform token info:id = "UsdPreviewSurface"',
            f"                color3f inputs:diffuseColor = {_fmt_vec3(m.diffuse_rgb)}",
            f"                float inputs:metallic = {m.metallic:.4f}",
            f"                float inputs:roughness = {m.roughness:.4f}",
            "                token outputs:surface",
            "            }",
            "        }",
        ])
    lines.append("    }")
    lines.append("")
    lines.append('    class Scope "Prototypes"')
    lines.append("    {")

    for p in prototypes:
        if p.material_name not in mat_names:
            raise ValueError(f"Unknown material_name: {p.material_name!r}")
        pn = _sanitize_prim(p.proto_id)
        mn = _sanitize_prim(p.material_name)
        pts_str = ", ".join(_fmt_vec3(pt) for pt in p.points_mm)
        cnt_str = ", ".join(str(c) for c in p.face_vertex_counts)
        idx_str = ", ".join(str(i) for i in p.face_vertex_indices)
        lines.extend([
            f'        def Mesh "{pn}"',
            "        {",
            f"            int[] faceVertexCounts = [{cnt_str}]",
            f"            int[] faceVertexIndices = [{idx_str}]",
            f"            point3f[] points = [{pts_str}]",
            f"            rel material:binding = </{root_prim}/Materials/{mn}>",
            "        }",
        ])
    lines.append("    }")
    lines.append("")

    xform_count = 1
    instance_count = 0

    def _emit_node(node: UsdXformNode, indent: int) -> None:
        nonlocal xform_count, instance_count
        xform_count += 1
        pad = " " * indent
        nn = _sanitize_prim(node.name)
        if node.prototype_id is not None:
            if node.prototype_id not in proto_ids:
                raise ValueError(f"Unknown prototype_id: {node.prototype_id!r}")
            pn = _sanitize_prim(node.prototype_id)
            instance_count += 1
            lines.append(f'{pad}def Xform "{nn}" (')
            lines.append(f"{pad}    instanceable = true")
            lines.append(f"{pad}    prepend references = </{root_prim}/Prototypes/{pn}>")
            lines.append(f"{pad})")
        else:
            lines.append(f'{pad}def Xform "{nn}"')
        lines.append(f"{pad}{{")
        lines.append(f"{pad}    double3 xformOp:translate = {_fmt_vec3(node.translation_mm)}")
        lines.append(f"{pad}    float3 xformOp:rotateXYZ = {_fmt_vec3(node.rotation_xyz_deg)}")
        lines.append(f"{pad}    float3 xformOp:scale = {_fmt_vec3(node.scale)}")
        lines.append(f'{pad}    uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ", "xformOp:scale"]')
        for ch in node.children:
            _emit_node(ch, indent + 4)
        lines.append(f"{pad}}}")

    for rn in root_nodes:
        _emit_node(rn, 4)

    lines.append("}\n")
    usda_text = "\n".join(lines)
    digest = hashlib.sha256(usda_text.encode("utf-8")).hexdigest()

    return UsdExportResult(
        usda_text=usda_text,
        material_count=len(materials),
        prototype_count=len(prototypes),
        instance_count=instance_count,
        xform_count=xform_count,
        sha256=digest,
    )


def parse_usda_scene(usda_text: str) -> UsdParsedSummary:
    """Parse and validate an exported `.usda` ASCII document."""
    ver_m = re.search(r"^#usda\s+([0-9.]+)", usda_text, re.MULTILINE)
    if not ver_m:
        raise ValueError("Missing #usda header.")
    up_m = re.search(r'upAxis\s*=\s*"([YZ])"', usda_text)
    mpu_m = re.search(r"metersPerUnit\s*=\s*([0-9.eE+-]+)", usda_text)
    mats = tuple(re.findall(r'def\s+Material\s+"([^"]+)"', usda_text))
    meshes = tuple(re.findall(r'def\s+Mesh\s+"([^"]+)"', usda_text))
    xforms = tuple(re.findall(r'def\s+Xform\s+"([^"]+)"', usda_text))
    inst_cnt = len(re.findall(r"instanceable\s*=\s*true", usda_text))
    return UsdParsedSummary(
        version=ver_m.group(1),
        up_axis=up_m.group(1) if up_m else "Y",
        meters_per_unit=float(mpu_m.group(1)) if mpu_m else 0.01,
        material_names=mats,
        mesh_names=meshes,
        xform_names=xforms,
        instanceable_count=inst_cnt,
    )
