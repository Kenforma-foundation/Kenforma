"""Large-assembly instanced glTF 2.0 / GLB & deduplicated STEP export.

Walks nested ``Assembly`` leaf instances via ``iter_world_leaves``, deduplicates
unique ``Part`` meshes and B-Rep solids by :func:`part_content_key`, and writes:

- **Instanced GLB 2.0** (:func:`export_assembly_glb_instanced`): repeated parts
  share a single glTF ``mesh``, ``bufferView``, and ``accessor`` referenced by
  per-instance scene ``nodes`` carrying 4x4 column-major ``matrix`` transforms.
- **Deduplicated STEP** (:func:`export_assembly_step_dedup`): evaluates each
  unique ``Part`` once via :class:`PartEvalCache` and places instances via
  ``BRepBuilderAPI_Transform`` before writing the assembled compound.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
from typing import Any
import warnings

import numpy as np

from kenforma.assembly._part_eval_cache import PartEvalCache, part_content_key

# glTF 2.0 spec §3.4: right-handed Y-up (+Y up, metres).
# Maps CAD Z-up (x, y, z) -> glTF Y-up (x, z, -y) with det = +1.
_R3_Z2Y = np.array(
    [
        [1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
        [0.0, -1.0, 0.0],
    ],
    dtype=np.float64,
)
_R4_Z2Y = np.array(
    [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, -1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ],
    dtype=np.float64,
)
_MM_TO_M: float = 0.001


@dataclass(frozen=True)
class InstancedAssemblyExportResult:
    """Metadata and statistics for an instanced assembly GLB export."""

    path: Path
    instance_count: int
    unique_mesh_count: int
    material_count: int
    glb_byte_length: int
    used_occ: bool
    sha256: str
    failed_leaves: tuple[tuple[str, str], ...] = ()


def _part_bbox_mesh_mm(part: Any) -> tuple[np.ndarray, np.ndarray]:
    """Fallback pure-Python 8-vertex / 12-triangle box mesh in CAD Z-up mm."""
    x0, y0, z0 = 0.0, 0.0, 0.0
    x1, y1, z1 = 100.0, 60.0, 20.0
    bbox_fn = getattr(part, 'bbox_si', None)
    if callable(bbox_fn):
        try:
            bb = bbox_fn()
            if bb is not None and len(bb) == 2 and len(bb[0]) == 3 and len(bb[1]) == 3:
                x0, y0, z0 = (float(c) * 1000.0 for c in bb[0])
                x1, y1, z1 = (float(c) * 1000.0 for c in bb[1])
            elif bb is not None and len(bb) == 6:
                x0, y0, z0 = float(bb[0]) * 1000.0, float(bb[1]) * 1000.0, float(bb[2]) * 1000.0
                x1, y1, z1 = float(bb[3]) * 1000.0, float(bb[4]) * 1000.0, float(bb[5]) * 1000.0
            if x1 <= x0:
                x1 = x0 + 1.0
            if y1 <= y0:
                y1 = y0 + 1.0
            if z1 <= z0:
                z1 = z0 + 1.0
        except Exception:
            pass
    verts = np.array(
        [
            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
        ],
        dtype=np.float32,
    )
    tris = np.array(
        [
            [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
            [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5],
        ],
        dtype=np.uint32,
    )
    return verts, tris


def _compute_normals_f32(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """Compute area-weighted smooth vertex normals as ``(N, 3)`` float32."""
    n_verts = int(verts.shape[0])
    acc = np.zeros((n_verts, 3), dtype=np.float64)
    v0 = verts[tris[:, 0]].astype(np.float64)
    v1 = verts[tris[:, 1]].astype(np.float64)
    v2 = verts[tris[:, 2]].astype(np.float64)
    fn = np.cross(v1 - v0, v2 - v0)
    for col in range(3):
        np.add.at(acc, tris[:, col], fn)
    norms = np.linalg.norm(acc, axis=1, keepdims=True)
    safe = np.where(norms > 1e-12, norms, 1.0)
    out = np.where(norms > 1e-12, acc / safe, np.array([0.0, 0.0, 1.0]))
    return out.astype(np.float32)


def _material_pbr_dict(part: Any) -> tuple[str, dict[str, Any]]:
    """Build a glTF 2.0 PBR material entry for *part*."""
    mat = getattr(part, 'material', None)
    mat_name = str(getattr(mat, 'name', '') or 'Aluminum-6061-T6')
    low = mat_name.lower()
    if 'steel' in low:
        rgba, metallic, roughness = [0.68, 0.70, 0.73, 1.0], 0.90, 0.28
    elif 'titanium' in low or 'ti' in low:
        rgba, metallic, roughness = [0.62, 0.60, 0.58, 1.0], 0.85, 0.32
    elif 'carbon' in low:
        rgba, metallic, roughness = [0.14, 0.14, 0.15, 1.0], 0.35, 0.32
    else:
        rgba, metallic, roughness = [0.78, 0.80, 0.83, 1.0], 0.85, 0.30
    return mat_name, {
        'name': mat_name,
        'pbrMetallicRoughness': {
            'baseColorFactor': rgba,
            'metallicFactor': metallic,
            'roughnessFactor': roughness,
        },
    }


def _verts_mm_zup_to_m_yup(verts_mm: np.ndarray) -> np.ndarray:
    """Convert ``(N, 3)`` CAD Z-up mm vertices to glTF 2.0 right-handed Y-up metres."""
    pts = np.asarray(verts_mm, dtype=np.float64).reshape(-1, 3) * _MM_TO_M
    return (pts @ _R3_Z2Y.T).astype(np.float32)


def _col_major_matrix_m_yup(transform_si: Any) -> list[float]:
    """Convert a 4x4 row-major SI (metres) Z-up transform to glTF 2.0 column-major Y-up metres."""
    mat = np.array(transform_si, dtype=np.float64, copy=True)
    if mat.shape != (4, 4):
        mat = np.eye(4, dtype=np.float64)
    mat_yup = _R4_Z2Y @ mat @ _R4_Z2Y.T
    # glTF 2.0 node.matrix is column-major (Fortran order)
    return [float(v) for v in mat_yup.T.ravel()]


def _append_aligned(buf: bytearray, data: bytes) -> tuple[int, int]:
    rem = len(buf) % 4
    if rem:
        buf.extend(b'\x00' * (4 - rem))
    offset = len(buf)
    buf.extend(data)
    return offset, len(data)


def _pack_glb_bytes(gltf_dict: dict[str, Any], bin_buf: bytearray) -> bytes:
    """Pack glTF 2.0 JSON + BIN payload into a spec-compliant GLB 2.0 binary."""
    json_bytes = json.dumps(gltf_dict, separators=(',', ':')).encode('utf-8')
    j_pad = (4 - (len(json_bytes) % 4)) % 4
    json_chunk = json_bytes + (b' ' * j_pad)

    b_pad = (4 - (len(bin_buf) % 4)) % 4
    bin_chunk = bytes(bin_buf) + (b'\x00' * b_pad)

    total_len = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    header = struct.pack('<4sII', b'glTF', 2, total_len)
    j_hdr = struct.pack('<II', len(json_chunk), 0x4E4F534A)
    b_hdr = struct.pack('<II', len(bin_chunk), 0x004E4942)
    return header + j_hdr + json_chunk + b_hdr + bin_chunk


def _tessellate_unique_part(
    part: Any,
    *,
    linear_deflection_mm: float = 0.25,
    use_occ: bool = True,
    allow_fallback: bool = False,
    leaf_name: str = '',
) -> tuple[np.ndarray, np.ndarray, bool, str | None]:
    """Return ``(verts_f32_m_yup, tris_u32, used_occ, build_error)`` for a unique ``Part``."""
    build_err: str | None = None
    if use_occ:
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.glb_multimaterial import tessellate_part_occ_mm

        try:
            tess = tessellate_part_occ_mm(
                part,
                linear_deflection_mm=linear_deflection_mm,
                propagate_build_errors=True,
            )
            if tess is not None:
                v_seq, t_seq = tess
                if v_seq and t_seq:
                    return (
                        _verts_mm_zup_to_m_yup(np.asarray(v_seq, dtype=np.float64)),
                        np.asarray(t_seq, dtype=np.uint32),
                        True,
                        None,
                    )
        except FeatureBuildError as exc:
            part_name = str(getattr(part, 'name', '') or '?')
            label = leaf_name or part_name
            msg = f"Leaf {label!r} (part {part_name!r}) failed B-Rep build: {exc}"
            if not allow_fallback:
                raise FeatureBuildError(msg) from exc
            warnings.warn(f"GLB export falling back to bbox for {msg}", RuntimeWarning, stacklevel=2)
            build_err = str(exc)
        except ImportError:
            pass
    verts_mm, tris = _part_bbox_mesh_mm(part)
    return _verts_mm_zup_to_m_yup(verts_mm), tris, False, build_err


def export_assembly_glb_instanced(
    assembly: Any,
    out_path: str | Path,
    *,
    linear_deflection_mm: float = 0.25,
    use_occ: bool = True,
    allow_fallback: bool = False,
) -> InstancedAssemblyExportResult:
    """Export an ``Assembly`` (including nested subassemblies) to instanced GLB 2.0.

    Per glTF 2.0 §3.4, geometry and node transforms are emitted in **metres**
    with a **right-handed Y-up** coordinate system ``(x, y, z) -> (x, z, -y)``.
    When ``use_occ=True`` and OpenCASCADE is installed, B-Rep ``FeatureBuildError``
    exceptions propagate unless ``allow_fallback=True`` (which records failures
    on ``result.failed_leaves`` and substitutes a bbox mesh).
    """
    from kenforma.assembly.subassembly import iter_world_leaves

    leaves = [
        leaf for leaf in iter_world_leaves(assembly, include_suppressed=False)
        if getattr(leaf, 'part', None) is not None
        and not bool(getattr(leaf, 'suppressed', False))
    ]
    if not leaves:
        raise ValueError(f"Assembly {getattr(assembly, 'name', '?')!r} has no active leaf instances to export.")

    bin_buf = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    mat_index_by_name: dict[str, int] = {}
    meshes: list[dict[str, Any]] = []
    mesh_index_by_key: dict[tuple[str, Any], int] = {}
    failed_by_key: dict[tuple[str, Any], str] = {}
    failed_leaves: list[tuple[str, str]] = []
    nodes: list[dict[str, Any]] = []
    any_occ = False

    def _add_buffer_accessor(
        arr: np.ndarray,
        *,
        component_type: int,
        acc_type: str,
        target: int,
        with_minmax: bool = False,
    ) -> int:
        raw = np.ascontiguousarray(arr).tobytes()
        offset, byte_len = _append_aligned(bin_buf, raw)
        bv_idx = len(buffer_views)
        buffer_views.append({
            'buffer': 0,
            'byteOffset': offset,
            'byteLength': byte_len,
            'target': target,
        })
        acc: dict[str, Any] = {
            'bufferView': bv_idx,
            'componentType': component_type,
            'count': int(arr.shape[0]),
            'type': acc_type,
        }
        if with_minmax and arr.size > 0:
            acc['min'] = [float(v) for v in arr.min(axis=0)]
            acc['max'] = [float(v) for v in arr.max(axis=0)]
        acc_idx = len(accessors)
        accessors.append(acc)
        return acc_idx

    for leaf in leaves:
        part = leaf.part
        leaf_name = str(getattr(leaf, 'name', f'inst_{len(nodes)}'))
        pkey = part_content_key(part)
        mesh_idx = mesh_index_by_key.get(pkey)
        if mesh_idx is None:
            verts, tris, used_occ_part, build_err = _tessellate_unique_part(
                part,
                linear_deflection_mm=linear_deflection_mm,
                use_occ=use_occ,
                allow_fallback=allow_fallback,
                leaf_name=leaf_name,
            )
            if build_err is not None:
                failed_by_key[pkey] = build_err
            any_occ = any_occ or used_occ_part
            normals = _compute_normals_f32(verts, tris)
            flat_idx = tris.reshape(-1)
            if int(verts.shape[0]) <= 65535:
                idx_arr = flat_idx.astype(np.uint16)
                idx_ctype = 5123  # UNSIGNED_SHORT
            else:
                idx_arr = flat_idx.astype(np.uint32)
                idx_ctype = 5125  # UNSIGNED_INT

            pos_acc = _add_buffer_accessor(
                verts, component_type=5126, acc_type='VEC3', target=34962, with_minmax=True,
            )
            nrm_acc = _add_buffer_accessor(
                normals, component_type=5126, acc_type='VEC3', target=34962,
            )
            idx_acc = _add_buffer_accessor(
                idx_arr, component_type=idx_ctype, acc_type='SCALAR', target=34963,
            )

            mat_name, mat_dict = _material_pbr_dict(part)
            mat_idx = mat_index_by_name.get(mat_name)
            if mat_idx is None:
                mat_idx = len(materials)
                mat_index_by_name[mat_name] = mat_idx
                materials.append(mat_dict)

            mesh_idx = len(meshes)
            mesh_index_by_key[pkey] = mesh_idx
            meshes.append({
                'name': str(getattr(part, 'name', f'part_{mesh_idx}')),
                'primitives': [{
                    'attributes': {'POSITION': pos_acc, 'NORMAL': nrm_acc},
                    'indices': idx_acc,
                    'material': mat_idx,
                }],
            })

        if pkey in failed_by_key:
            failed_leaves.append((leaf_name, failed_by_key[pkey]))
        nodes.append({
            'name': leaf_name,
            'mesh': mesh_idx,
            'matrix': _col_major_matrix_m_yup(leaf.transform),
        })

    scene_name = str(getattr(assembly, 'name', 'KenformaAssembly') or 'KenformaAssembly')
    gltf_dict: dict[str, Any] = {
        'asset': {'version': '2.0', 'generator': 'Kenforma Instanced Assembly Exporter'},
        'scene': 0,
        'scenes': [{'name': scene_name, 'nodes': list(range(len(nodes)))}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
        'accessors': accessors,
        'bufferViews': buffer_views,
        'buffers': [{'byteLength': len(bin_buf)}],
    }

    glb_bytes = _pack_glb_bytes(gltf_dict, bin_buf)
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(glb_bytes)

    return InstancedAssemblyExportResult(
        path=dest,
        instance_count=len(nodes),
        unique_mesh_count=len(meshes),
        material_count=len(materials),
        glb_byte_length=len(glb_bytes),
        used_occ=any_occ,
        sha256=hashlib.sha256(glb_bytes).hexdigest(),
        failed_leaves=tuple(failed_leaves),
    )


def export_assembly_step_dedup(
    assembly: Any,
    out_path: str | Path,
) -> tuple[Path, int, int]:
    """Export an ``Assembly`` to STEP with :class:`PartEvalCache` deduplication.

    Returns ``(written_path, instance_count, unique_evaluations)``.
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    cache = PartEvalCache()
    placed_leaves = cache.evaluate_assembly_leaves(assembly, include_suppressed=False)
    if not placed_leaves:
        raise ValueError(f"Assembly {getattr(assembly, 'name', '?')!r} has no active solids for STEP export.")

    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    for _leaf, solid in placed_leaves:
        builder.Add(comp, solid)

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(comp, STEPControl_AsIs)
    status = writer.Write(str(dest))
    if status != IFSelect_RetDone:
        raise RuntimeError(f"STEPControl_Writer.Write failed with status {status} for {dest}")
    stats = cache.stats()
    return dest, len(placed_leaves), stats.unique_evaluations


__all__ = [
    'InstancedAssemblyExportResult',
    'export_assembly_glb_instanced',
    'export_assembly_step_dedup',
]
