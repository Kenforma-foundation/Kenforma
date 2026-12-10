"""Hierarchical glTF 2.0 / GLB assembly exporter with PBR materials and explode animations.

Supports mesh instancing across multiple assembly nodes, metallic-roughness PBR
materials, keyframe explode translation animations, binary GLB 2.0 packing,
and deterministic SHA-256 asset manifests.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
from dataclasses import dataclass
from typing import Any, Sequence

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]


@dataclass(frozen=True)
class PBRMaterialSpec:
    """glTF 2.0 PBR metallic-roughness material specification."""

    name: str
    base_color_rgba: tuple[float, float, float, float] = (0.78, 0.80, 0.82, 1.0)
    metallic_factor: float = 0.85
    roughness_factor: float = 0.30
    emissive_rgb: Vec3 = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class MeshPrimitiveSpec:
    """Indexed triangle mesh primitive referenced by one or more assembly nodes."""

    mesh_id: str
    vertices: tuple[Vec3, ...]
    indices: tuple[int, ...]
    material_name: str
    normals: tuple[Vec3, ...] | None = None

    def __post_init__(self) -> None:
        if not self.mesh_id or not self.vertices or not self.indices:
            raise ValueError("MeshPrimitiveSpec requires non-empty mesh_id, vertices, and indices.")
        if len(self.indices) % 3 != 0:
            raise ValueError("Triangle indices length must be a multiple of 3.")


@dataclass(frozen=True)
class AssemblyNodeSpec:
    """Scene-graph node supporting instancing, transforms, and explode vectors."""

    node_id: str
    mesh_id: str | None = None
    translation: Vec3 = (0.0, 0.0, 0.0)
    rotation_xyzw: Quat = (0.0, 0.0, 0.0, 1.0)
    scale: Vec3 = (1.0, 1.0, 1.0)
    children: tuple[str, ...] = ()
    explode_vector: Vec3 = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class GltfAssemblyExportResult:
    """Exported glTF 2.0 JSON, packed GLB 2.0 bytes, and deterministic manifest."""

    gltf_json: str
    glb_bytes: bytes
    node_count: int
    mesh_count: int
    material_count: int
    animation_count: int
    buffer_byte_length: int
    sha256: str


def _compute_vertex_normals(
    vertices: Sequence[Vec3],
    indices: Sequence[int],
) -> tuple[Vec3, ...]:
    acc = [[0.0, 0.0, 0.0] for _ in vertices]
    for i in range(0, len(indices), 3):
        i0, i1, i2 = indices[i], indices[i + 1], indices[i + 2]
        p0, p1, p2 = vertices[i0], vertices[i1], vertices[i2]
        e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
        n = (
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        )
        for idx in (i0, i1, i2):
            acc[idx][0] += n[0]
            acc[idx][1] += n[1]
            acc[idx][2] += n[2]
    out: list[Vec3] = []
    for nx, ny, nz in acc:
        norm = math.sqrt(nx * nx + ny * ny + nz * nz)
        out.append((0.0, 0.0, 1.0) if norm <= 1e-12 else (nx / norm, ny / norm, nz / norm))
    return tuple(out)


def _append_aligned(buf: bytearray, data: bytes) -> tuple[int, int]:
    while len(buf) % 4 != 0:
        buf.append(0)
    offset = len(buf)
    buf.extend(data)
    return offset, len(data)


def export_gltf_pbr_assembly(
    nodes: Sequence[AssemblyNodeSpec],
    meshes: Sequence[MeshPrimitiveSpec],
    materials: Sequence[PBRMaterialSpec],
    scene_name: str = "KenformaAssembly",
    explode_duration_s: float = 2.0,
) -> GltfAssemblyExportResult:
    """Export a hierarchical assembly to glTF 2.0 JSON and packed GLB 2.0 binary."""
    if not nodes or not meshes or not materials:
        raise ValueError("nodes, meshes, and materials must all be non-empty.")

    mat_index = {m.name: idx for idx, m in enumerate(materials)}
    mesh_index = {m.mesh_id: idx for idx, m in enumerate(meshes)}
    node_index = {n.node_id: idx for idx, n in enumerate(nodes)}

    bin_buf = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []

    def _add_accessor(
        raw: bytes,
        component_type: int,
        count: int,
        acc_type: str,
        target: int | None = None,
        min_vals: list[float] | None = None,
        max_vals: list[float] | None = None,
    ) -> int:
        offset, length = _append_aligned(bin_buf, raw)
        bv: dict[str, Any] = {"buffer": 0, "byteOffset": offset, "byteLength": length}
        if target is not None:
            bv["target"] = target
        bv_idx = len(buffer_views)
        buffer_views.append(bv)
        acc: dict[str, Any] = {
            "bufferView": bv_idx,
            "componentType": component_type,
            "count": count,
            "type": acc_type,
        }
        if min_vals is not None:
            acc["min"] = min_vals
        if max_vals is not None:
            acc["max"] = max_vals
        acc_idx = len(accessors)
        accessors.append(acc)
        return acc_idx

    gltf_materials: list[dict[str, Any]] = []
    for m in materials:
        gltf_materials.append(
            {
                "name": m.name,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [float(c) for c in m.base_color_rgba],
                    "metallicFactor": float(m.metallic_factor),
                    "roughnessFactor": float(m.roughness_factor),
                },
                "emissiveFactor": [float(c) for c in m.emissive_rgb],
            }
        )

    gltf_meshes: list[dict[str, Any]] = []
    for mesh in meshes:
        if mesh.material_name not in mat_index:
            raise ValueError(f"Unknown material_name: {mesh.material_name!r}")
        pos_bytes = b"".join(struct.pack("<3f", *v) for v in mesh.vertices)
        xs = [v[0] for v in mesh.vertices]
        ys = [v[1] for v in mesh.vertices]
        zs = [v[2] for v in mesh.vertices]
        pos_acc = _add_accessor(
            pos_bytes,
            5126,
            len(mesh.vertices),
            "VEC3",
            target=34962,
            min_vals=[float(min(xs)), float(min(ys)), float(min(zs))],
            max_vals=[float(max(xs)), float(max(ys)), float(max(zs))],
        )
        normals = mesh.normals or _compute_vertex_normals(mesh.vertices, mesh.indices)
        nrm_bytes = b"".join(struct.pack("<3f", *n) for n in normals)
        nrm_acc = _add_accessor(nrm_bytes, 5126, len(normals), "VEC3", target=34962)

        idx_bytes = struct.pack(f"<{len(mesh.indices)}I", *mesh.indices)
        idx_acc = _add_accessor(idx_bytes, 5125, len(mesh.indices), "SCALAR", target=34963)
        gltf_meshes.append(
            {
                "name": mesh.mesh_id,
                "primitives": [
                    {
                        "attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc},
                        "indices": idx_acc,
                        "material": mat_index[mesh.material_name],
                    }
                ],
            }
        )

    child_set: set[str] = set()
    for n in nodes:
        for cid in n.children:
            if cid not in node_index:
                raise ValueError(f"Unknown child node_id: {cid!r}")
            child_set.add(cid)

    gltf_nodes: list[dict[str, Any]] = []
    for n in nodes:
        nd: dict[str, Any] = {
            "name": n.node_id,
            "translation": [float(c) for c in n.translation],
            "rotation": [float(c) for c in n.rotation_xyzw],
            "scale": [float(c) for c in n.scale],
        }
        if n.mesh_id is not None:
            if n.mesh_id not in mesh_index:
                raise ValueError(f"Unknown mesh_id: {n.mesh_id!r}")
            nd["mesh"] = mesh_index[n.mesh_id]
        if n.children:
            nd["children"] = [node_index[c] for c in n.children]
        gltf_nodes.append(nd)

    root_indices = [idx for idx, n in enumerate(nodes) if n.node_id not in child_set]

    # Build explode animation for any node with a non-zero explode_vector
    animations: list[dict[str, Any]] = []
    anim_nodes = [
        (idx, n) for idx, n in enumerate(nodes) if any(abs(c) > 1e-9 for c in n.explode_vector)
    ]
    if anim_nodes:
        time_bytes = struct.pack("<2f", 0.0, float(explode_duration_s))
        time_acc = _add_accessor(
            time_bytes, 5126, 2, "SCALAR", min_vals=[0.0], max_vals=[float(explode_duration_s)]
        )
        channels: list[dict[str, Any]] = []
        samplers: list[dict[str, Any]] = []
        for n_idx, n in anim_nodes:
            p0 = n.translation
            p1 = (
                p0[0] + n.explode_vector[0],
                p0[1] + n.explode_vector[1],
                p0[2] + n.explode_vector[2],
            )
            val_bytes = struct.pack("<6f", *p0, *p1)
            val_acc = _add_accessor(val_bytes, 5126, 2, "VEC3")
            s_idx = len(samplers)
            samplers.append({"input": time_acc, "interpolation": "LINEAR", "output": val_acc})
            channels.append({"sampler": s_idx, "target": {"node": n_idx, "path": "translation"}})
        animations.append({"name": "ExplodeView", "channels": channels, "samplers": samplers})

    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)

    gltf_doc: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "Kenforma glTF PBR Exporter"},
        "scene": 0,
        "scenes": [{"name": scene_name, "nodes": root_indices}],
        "nodes": gltf_nodes,
        "meshes": gltf_meshes,
        "materials": gltf_materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_buf)}],
    }
    if animations:
        gltf_doc["animations"] = animations

    json_str = json.dumps(gltf_doc, sort_keys=True, separators=(",", ":"))
    json_bytes = json_str.encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    glb = bytearray()
    glb.extend(struct.pack("<4sII", b"glTF", 2, total_len))
    glb.extend(struct.pack("<II", len(json_bytes), 0x4E4F534A))
    glb.extend(json_bytes)
    glb.extend(struct.pack("<II", len(bin_buf), 0x004E4942))
    glb.extend(bin_buf)
    glb_bytes = bytes(glb)
    digest = hashlib.sha256(glb_bytes).hexdigest()

    return GltfAssemblyExportResult(
        gltf_json=json_str,
        glb_bytes=glb_bytes,
        node_count=len(gltf_nodes),
        mesh_count=len(gltf_meshes),
        material_count=len(gltf_materials),
        animation_count=len(animations),
        buffer_byte_length=len(bin_buf),
        sha256=digest,
    )


def parse_glb_container(glb_bytes: bytes) -> tuple[dict[str, Any], bytes]:
    """Parse and validate a GLB 2.0 binary container into (gltf_dict, bin_chunk)."""
    if len(glb_bytes) < 28:
        raise ValueError("GLB buffer is too short.")
    magic, version, total_len = struct.unpack_from("<4sII", glb_bytes, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"Invalid GLB header: magic={magic!r}, version={version}")
    if total_len != len(glb_bytes):
        raise ValueError(f"GLB length mismatch: header={total_len}, actual={len(glb_bytes)}")
    j_len, j_type = struct.unpack_from("<II", glb_bytes, 12)
    if j_type != 0x4E4F534A:
        raise ValueError("First GLB chunk is not JSON.")
    json_slice = glb_bytes[20 : 20 + j_len]
    b_off = 20 + j_len
    b_len, b_type = struct.unpack_from("<II", glb_bytes, b_off)
    if b_type != 0x004E4942:
        raise ValueError("Second GLB chunk is not BIN.")
    bin_slice = glb_bytes[b_off + 8 : b_off + 8 + b_len]
    return json.loads(json_slice.decode("utf-8")), bin_slice
