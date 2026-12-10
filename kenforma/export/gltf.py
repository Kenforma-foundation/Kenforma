"""Per-instance glTF 2.0 / GLB mesh exporter for Kenforma Parts & Assemblies (#4805).

Preserves per-instance scene node names, 4x4 rigid transforms, and PBR
``metallicRoughness`` material colors for downstream rendering pipelines.

Supports:
- Kenforma ``Assembly`` (one glTF node per instance, shared prototype meshes,
  exact SI-meter transforms, per-part PBR material colors, ITAR gate enforced).
- Kenforma ``Part`` (single named node with PBR material color, ITAR gate enforced).
- Pure-Python sequences of :class:`GltfMeshInstance` or ``dict`` (zero OCC needed).

Zero OCC, PyQt6, or OpenGL imports at module load (OCC is imported lazily only
when tessellating a ``Part`` or ``Assembly``).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import math
from pathlib import Path
import struct
from typing import Any, Sequence

import numpy as np

from kenforma.export.step import ITARViolationError

_GLB_MAGIC = b'glTF'
_GLB_VERSION = 2
_CHUNK_JSON = 0x4E4F534A  # b'JSON'
_CHUNK_BIN = 0x004E4942   # b'BIN\0'

_ARRAY_BUFFER = 34962
_ELEMENT_ARRAY_BUFFER = 34963
_COMPONENT_FLOAT = 5126
_COMPONENT_UINT32 = 5125

@dataclass(frozen=True)
class GltfMeshInstance:
    """Pure-Python mesh instance with name, vertices, triangles, PBR color & 4x4 transform."""
    name: str
    vertices: np.ndarray | Sequence[Sequence[float]]
    triangles: np.ndarray | Sequence[Sequence[int]]
    color_rgba: tuple[float, float, float, float] = (0.75, 0.78, 0.82, 1.0)
    metallic: float = 0.2
    roughness: float = 0.5
    transform_4x4: np.ndarray | Sequence[Sequence[float]] | None = None
    material_name: str = ''

@dataclass(frozen=True)
class GltfExportResult:
    """Summary of a written ``.glb`` or ``.gltf`` export."""
    path: str
    format: str
    node_names: tuple[str, ...]
    node_count: int
    mesh_count: int
    material_count: int
    total_vertices: int
    total_triangles: int
    byte_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'path': self.path, 'format': self.format, 'node_names': list(self.node_names),
            'node_count': self.node_count, 'mesh_count': self.mesh_count,
            'material_count': self.material_count, 'total_vertices': self.total_vertices,
            'total_triangles': self.total_triangles, 'byte_count': self.byte_count,
        }

def _check_itar_part(part: Any, allow_itar: bool) -> None:
    if allow_itar:
        return
    cls = getattr(part, 'classification', None)
    if cls is not None and str(cls).strip().upper() in ('ITAR', 'CLASSIFIED', 'CONTROLLED'):
        raise ITARViolationError(
            f'glTF/GLB export refused for {cls} part {getattr(part, "name", "<unnamed>")!r} '
            '(pass allow_itar=True to override).'
        )

def _extract_pbr_from_part(part: Any) -> tuple[str, tuple[float, float, float, float], float, float]:
    mat = getattr(part, 'material', None)
    if mat is None:
        return ('default', (0.75, 0.78, 0.82, 1.0), 0.2, 0.5)
    mname = str(getattr(mat, 'name', 'material'))
    albedo = getattr(mat, 'albedo', (0.75, 0.78, 0.82))
    if isinstance(albedo, (tuple, list, np.ndarray)) and len(albedo) >= 3:
        r, g, b = float(albedo[0]), float(albedo[1]), float(albedo[2])
        a = float(albedo[3]) if len(albedo) >= 4 else 1.0
    else:
        r, g, b, a = 0.75, 0.78, 0.82, 1.0
    metallic = float(np.clip(getattr(mat, 'metallic', 0.2), 0.0, 1.0))
    roughness = float(np.clip(getattr(mat, 'roughness', 0.5), 0.0, 1.0))
    return (
        mname,
        (float(np.clip(r, 0.0, 1.0)), float(np.clip(g, 0.0, 1.0)), float(np.clip(b, 0.0, 1.0)), float(np.clip(a, 0.0, 1.0))),
        metallic,
        roughness,
    )

def _validate_mesh(vertices: Any, triangles: Any) -> tuple[np.ndarray, np.ndarray]:
    verts = np.asarray(vertices, dtype=np.float32)
    tris = np.asarray(triangles, dtype=np.uint32)
    if verts.ndim != 2 or verts.shape[1] != 3 or verts.shape[0] < 3:
        raise ValueError(f'vertices must have shape (V, 3) with V >= 3, got {verts.shape}.')
    if not np.all(np.isfinite(verts)):
        raise ValueError('vertices contains non-finite coordinates.')
    if tris.ndim != 2 or tris.shape[1] != 3 or tris.shape[0] < 1:
        raise ValueError(f'triangles must have shape (T, 3) with T >= 1, got {tris.shape}.')
    if int(np.max(tris)) >= verts.shape[0]:
        raise ValueError(f'triangles index out of bounds for {verts.shape[0]} vertices.')
    return verts, tris

def _vertex_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    v64 = verts.astype(np.float64)
    v0 = v64[tris[:, 0]]
    v1 = v64[tris[:, 1]]
    v2 = v64[tris[:, 2]]
    fnorm = np.cross(v1 - v0, v2 - v0)
    accum = np.zeros_like(v64)
    np.add.at(accum, tris[:, 0], fnorm)
    np.add.at(accum, tris[:, 1], fnorm)
    np.add.at(accum, tris[:, 2], fnorm)
    lens = np.linalg.norm(accum, axis=1, keepdims=True)
    safe = np.where(lens > 1e-15, lens, 1.0)
    out = np.where(lens > 1e-15, accum / safe, np.array([0.0, 0.0, 1.0]))
    return out.astype(np.float32)

def _coerce_transform_col_major(t: Any) -> list[float] | None:
    if t is None:
        return None
    mat = np.asarray(t, dtype=np.float64)
    if mat.shape != (4, 4) or not np.all(np.isfinite(mat)):
        raise ValueError(f'transform_4x4 must be a finite 4x4 matrix, got shape {mat.shape}.')
    if np.allclose(mat, np.eye(4), atol=1e-12):
        return None
    # glTF 2.0 stores 4x4 matrices in column-major order
    return [float(v) for v in mat.T.reshape(16)]

def _tessellate_part(part: Any, deflection_mm: float, scale: float) -> tuple[np.ndarray, np.ndarray]:
    from kenforma.additive.export_3mf_stl import tessellate_occ_shape
    from kenforma.export._step.evaluator import FeatureEvaluator

    compound, _solids = FeatureEvaluator(part).evaluate(use_cache=True)
    if compound is None or (hasattr(compound, 'IsNull') and compound.IsNull()):
        raise ValueError(f'Part {getattr(part, "name", "<unnamed>")!r} evaluated to an empty solid.')
    verts_mm, tris = tessellate_occ_shape(compound, linear_deflection_mm=deflection_mm)
    return (verts_mm * scale).astype(np.float32), tris.astype(np.uint32)

def _collect_instances(
    target: Any,
    *,
    deflection_mm: float,
    units: str,
    allow_itar: bool,
) -> list[GltfMeshInstance]:
    unit_norm = str(units).strip().lower()
    if unit_norm not in ('m', 'mm'):
        raise ValueError(f"units must be 'm' or 'mm', got {units!r}")
    scale = 1e-3 if unit_norm == 'm' else 1.0

    # 1. Kenforma Assembly (duck-typed to avoid heavy imports)
    if target is not None and type(target).__name__ == 'Assembly' and hasattr(target, 'instances'):
        from kenforma.assembly.explode import instance_export_transform

        instances_raw = list(target.instances.values()) if isinstance(target.instances, dict) else list(target.instances)
        if not instances_raw:
            raise ValueError('Assembly has no instances to export.')
        proto_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        out: list[GltfMeshInstance] = []
        for inst in instances_raw:
            part = inst.part
            _check_itar_part(part, allow_itar)
            pid = id(part)
            if pid not in proto_cache:
                proto_cache[pid] = _tessellate_part(part, deflection_mm, scale)
            verts, tris = proto_cache[pid]
            mname, rgba, met, rough = _extract_pbr_from_part(part)
            mat = np.asarray(instance_export_transform(inst), dtype=np.float64).copy()
            if unit_norm == 'mm':
                mat[:3, 3] *= 1000.0
            out.append(GltfMeshInstance(
                name=str(getattr(inst, 'name', getattr(part, 'name', 'instance'))),
                vertices=verts,
                triangles=tris,
                color_rgba=rgba,
                metallic=met,
                roughness=rough,
                transform_4x4=mat,
                material_name=mname,
            ))
        return out

    # 2. Single Kenforma Part
    if target is not None and hasattr(target, '_features'):
        _check_itar_part(target, allow_itar)
        verts, tris = _tessellate_part(target, deflection_mm, scale)
        mname, rgba, met, rough = _extract_pbr_from_part(target)
        return [GltfMeshInstance(
            name=str(getattr(target, 'name', 'part')),
            vertices=verts,
            triangles=tris,
            color_rgba=rgba,
            metallic=met,
            roughness=rough,
            transform_4x4=None,
            material_name=mname,
        )]

    # 3. Sequence of GltfMeshInstance or dict
    if isinstance(target, (list, tuple)) and target:
        parsed: list[GltfMeshInstance] = []
        for idx, item in enumerate(target):
            if isinstance(item, GltfMeshInstance):
                parsed.append(item)
            elif isinstance(item, dict):
                rgba_raw = item.get('color_rgba', (0.75, 0.78, 0.82, 1.0))
                rgba = (float(rgba_raw[0]), float(rgba_raw[1]), float(rgba_raw[2]), float(rgba_raw[3]) if len(rgba_raw) > 3 else 1.0)
                parsed.append(GltfMeshInstance(
                    name=str(item['name']),
                    vertices=item['vertices'],
                    triangles=item['triangles'],
                    color_rgba=rgba,
                    metallic=float(item.get('metallic', 0.2)),
                    roughness=float(item.get('roughness', 0.5)),
                    transform_4x4=item.get('transform_4x4'),
                    material_name=str(item.get('material_name', f'mat_{idx}')),
                ))
            else:
                raise TypeError(f'target[{idx}] must be GltfMeshInstance or dict, got {type(item).__name__}.')
        return parsed

    raise TypeError(f'Expected Assembly, Part, or non-empty sequence of GltfMeshInstance/dict, got {type(target).__name__}.')

def _build_gltf_document(instances: Sequence[GltfMeshInstance]) -> tuple[dict[str, Any], bytes, int, int]:
    bin_chunks: list[bytes] = []
    bin_offset = 0
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []

    def _append_bytes(raw: bytes, target_type: int) -> int:
        nonlocal bin_offset
        pad = (-len(raw)) % 4
        bv_idx = len(buffer_views)
        buffer_views.append({'buffer': 0, 'byteOffset': bin_offset, 'byteLength': len(raw), 'target': target_type})
        bin_chunks.append(raw + (b'\x00' * pad))
        bin_offset += len(raw) + pad
        return bv_idx

    total_verts = 0
    total_tris = 0

    for idx, inst in enumerate(instances):
        verts, tris = _validate_mesh(inst.vertices, inst.triangles)
        norms = _vertex_normals(verts, tris)
        indices_flat = tris.reshape(-1)
        total_verts += int(verts.shape[0])
        total_tris += int(tris.shape[0])

        bv_pos = _append_bytes(verts.astype('<f4').tobytes(), _ARRAY_BUFFER)
        bv_nrm = _append_bytes(norms.astype('<f4').tobytes(), _ARRAY_BUFFER)
        bv_idx = _append_bytes(indices_flat.astype('<u4').tobytes(), _ELEMENT_ARRAY_BUFFER)

        acc_pos = len(accessors)
        accessors.append({
            'bufferView': bv_pos, 'componentType': _COMPONENT_FLOAT, 'count': int(verts.shape[0]), 'type': 'VEC3',
            'min': [float(v) for v in np.min(verts, axis=0)], 'max': [float(v) for v in np.max(verts, axis=0)],
        })
        acc_nrm = len(accessors)
        accessors.append({'bufferView': bv_nrm, 'componentType': _COMPONENT_FLOAT, 'count': int(norms.shape[0]), 'type': 'VEC3'})
        acc_idx = len(accessors)
        accessors.append({'bufferView': bv_idx, 'componentType': _COMPONENT_UINT32, 'count': int(indices_flat.size), 'type': 'SCALAR'})

        mat_idx = len(materials)
        r, g, b, a = inst.color_rgba
        mat_entry: dict[str, Any] = {
            'name': inst.material_name or f'{inst.name}_mat',
            'pbrMetallicRoughness': {
                'baseColorFactor': [round(r, 6), round(g, 6), round(b, 6), round(a, 6)],
                'metallicFactor': round(float(inst.metallic), 6),
                'roughnessFactor': round(float(inst.roughness), 6),
            },
        }
        if a < 0.999:
            mat_entry['alphaMode'] = 'BLEND'
        materials.append(mat_entry)

        mesh_idx = len(meshes)
        meshes.append({
            'name': f'{inst.name}_mesh',
            'primitives': [{
                'attributes': {'POSITION': acc_pos, 'NORMAL': acc_nrm},
                'indices': acc_idx,
                'material': mat_idx,
                'mode': 4,  # TRIANGLES
            }],
        })

        node_entry: dict[str, Any] = {'name': inst.name, 'mesh': mesh_idx}
        col_mat = _coerce_transform_col_major(inst.transform_4x4)
        if col_mat is not None:
            node_entry['matrix'] = col_mat
        nodes.append(node_entry)

    bin_blob = b''.join(bin_chunks)
    doc: dict[str, Any] = {
        'asset': {'version': '2.0', 'generator': 'Kenforma CAD'},
        'scene': 0,
        'scenes': [{'name': 'KenformaScene', 'nodes': list(range(len(nodes)))}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
        'accessors': accessors,
        'bufferViews': buffer_views,
        'buffers': [{'byteLength': len(bin_blob)}],
    }
    return doc, bin_blob, total_verts, total_tris

def export_glb(
    target: Any,
    out_path: str | Path,
    *,
    deflection_mm: float = 0.2,
    units: str = 'm',
    allow_itar: bool = False,
) -> GltfExportResult:
    """Export a ``Part``, ``Assembly``, or mesh-instance list to binary glTF 2.0 (``.glb``)."""
    if not math.isfinite(deflection_mm) or deflection_mm <= 0.0:
        raise ValueError(f'deflection_mm must be finite and > 0, got {deflection_mm!r}')
    instances = _collect_instances(target, deflection_mm=deflection_mm, units=units, allow_itar=allow_itar)
    doc, bin_blob, total_verts, total_tris = _build_gltf_document(instances)

    json_bytes = json.dumps(doc, separators=(',', ':')).encode('utf-8')
    json_pad = (-len(json_bytes)) % 4
    json_chunk = json_bytes + (b' ' * json_pad)

    bin_pad = (-len(bin_blob)) % 4
    bin_chunk = bin_blob + (b'\x00' * bin_pad)

    total_len = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    glb = (
        _GLB_MAGIC
        + struct.pack('<II', _GLB_VERSION, total_len)
        + struct.pack('<II', len(json_chunk), _CHUNK_JSON)
        + json_chunk
        + struct.pack('<II', len(bin_chunk), _CHUNK_BIN)
        + bin_chunk
    )

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(glb)

    return GltfExportResult(
        path=str(dest),
        format='glb',
        node_names=tuple(i.name for i in instances),
        node_count=len(doc['nodes']),
        mesh_count=len(doc['meshes']),
        material_count=len(doc['materials']),
        total_vertices=total_verts,
        total_triangles=total_tris,
        byte_count=len(glb),
    )

def export_gltf(
    target: Any,
    out_path: str | Path,
    *,
    binary: bool | None = None,
    deflection_mm: float = 0.2,
    units: str = 'm',
    allow_itar: bool = False,
) -> GltfExportResult:
    """Export to ``.glb`` (when ``binary=True`` or ``.glb`` suffix) or embedded ``.gltf`` JSON."""
    dest = Path(out_path)
    use_glb = (dest.suffix.lower() == '.glb') if binary is None else bool(binary)
    if use_glb:
        return export_glb(target, dest, deflection_mm=deflection_mm, units=units, allow_itar=allow_itar)

    if not math.isfinite(deflection_mm) or deflection_mm <= 0.0:
        raise ValueError(f'deflection_mm must be finite and > 0, got {deflection_mm!r}')
    instances = _collect_instances(target, deflection_mm=deflection_mm, units=units, allow_itar=allow_itar)
    doc, bin_blob, total_verts, total_tris = _build_gltf_document(instances)
    doc['buffers'][0]['uri'] = 'data:application/octet-stream;base64,' + base64.b64encode(bin_blob).decode('ascii')

    payload = json.dumps(doc, indent=2).encode('utf-8')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(payload)

    return GltfExportResult(
        path=str(dest),
        format='gltf',
        node_names=tuple(i.name for i in instances),
        node_count=len(doc['nodes']),
        mesh_count=len(doc['meshes']),
        material_count=len(doc['materials']),
        total_vertices=total_verts,
        total_triangles=total_tris,
        byte_count=len(payload),
    )

def read_glb_summary(path: str | Path) -> dict[str, Any]:
    """Validate and parse a ``.glb`` (or ``.gltf``) file into a deterministic summary dict."""
    src = Path(path)
    raw = src.read_bytes()
    if raw[:4] == _GLB_MAGIC:
        if len(raw) < 20:
            raise ValueError(f'GLB file too short ({len(raw)} bytes).')
        version, total_len = struct.unpack('<II', raw[4:12])
        if version != _GLB_VERSION:
            raise ValueError(f'Unsupported GLB version {version} (expected 2).')
        if total_len != len(raw):
            raise ValueError(f'GLB length mismatch: header={total_len}, file={len(raw)}.')
        j_len, j_type = struct.unpack('<II', raw[12:20])
        if j_type != _CHUNK_JSON or j_len % 4 != 0:
            raise ValueError('Invalid or unaligned GLB JSON chunk.')
        doc = json.loads(raw[20:20 + j_len].decode('utf-8'))
        bin_hdr_off = 20 + j_len
        if bin_hdr_off + 8 <= len(raw):
            b_len, b_type = struct.unpack('<II', raw[bin_hdr_off:bin_hdr_off + 8])
            if b_type != _CHUNK_BIN or b_len % 4 != 0:
                raise ValueError('Invalid or unaligned GLB BIN chunk.')
        fmt = 'glb'
    else:
        doc = json.loads(raw.decode('utf-8'))
        fmt = 'gltf'

    nodes = doc.get('nodes', [])
    accessors = doc.get('accessors', [])
    meshes = doc.get('meshes', [])
    total_verts = sum(accessors[m['primitives'][0]['attributes']['POSITION']]['count'] for m in meshes)
    total_tris = sum(accessors[m['primitives'][0]['indices']]['count'] // 3 for m in meshes)

    return {
        'path': str(src), 'format': fmt, 'version': doc.get('asset', {}).get('version'),
        'byte_count': len(raw), 'node_names': [n.get('name', '') for n in nodes],
        'nodes': nodes, 'materials': doc.get('materials', []), 'mesh_count': len(meshes),
        'total_vertices': total_verts, 'total_triangles': total_tris,
    }
